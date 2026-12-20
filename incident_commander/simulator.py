"""Stateful, deterministic incident simulator (SQLite-backed). ALL operations are simulated.

The simulator holds the *operational state* of fictional services: configuration, deployment
history, health metrics and failure-injection settings. State only changes through
`apply_action` (called exclusively by the approved-remediation tool) or an explicit,
user-initiated `reset_scenario`. Recovery is computed by deterministic scenario rules from the
mutated state; nothing returns pre-written success text.

The same database also holds the governance records (approvals, action receipts) and the
audit trail, so they persist across application restarts.
"""
from __future__ import annotations

import copy
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from incident_commander.settings import get_agent_settings

# --------------------------------------------------------------------------- scenarios
HEALTHY = {"checkout-service": {"status": "healthy", "error_rate": 0.004, "p95_latency_ms": 420, "db_conn_util": 0.64,
                                "availability": 0.996}}


def _checkout_degraded() -> dict:
    return {"status": "degraded", "error_rate": 0.31, "p95_latency_ms": 30000, "db_conn_util": 1.0, "availability": 0.69}


SCENARIOS: dict[str, dict[str, Any]] = {
    "checkout-pool": {
        "title": "Checkout outage after DB pool reduction",
        "incident_id": "INC-001", "service": "checkout-service", "now": "2026-12-15T10:40:00Z",
        "description": "Checkout requests time out after a production deployment window.",
        "config": {"checkout-service": {"db.pool.max_size": 20, "version": "v2.4.1"}},
        "health": {"checkout-service": _checkout_degraded(),
                   "payment-service": {"status": "healthy", "error_rate": 0.002, "p95_latency_ms": 380,
                                       "db_conn_util": 0.0, "availability": 0.999}},
        "deployments": [
            {"deployment_id": "CFG-9931", "kind": "config", "service": "checkout-service", "at": "2026-12-15T09:00:00Z",
             "previous_version": "config@1187", "current_version": "config@1188",
             "diff": {"db.pool.max_size": {"from": 100, "to": 20}}, "source": "PR #482"},
            {"deployment_id": "DEPLOY-v2.4.1", "kind": "code", "service": "checkout-service", "at": "2026-12-15T10:00:00Z",
             "previous_version": "v2.4.0", "current_version": "v2.4.1",
             "diff": {"payment_retries": {"from": 0, "to": 3}}, "source": "release notes"},
        ],
        # deterministic recovery rule: which state makes the service healthy again
        "rule": {"type": "pool", "healthy_min_pool": 80, "residual_error": 0.0},
    },
    "checkout-pool-retry-storm": {
        "title": "Checkout outage where restoring the pool is not enough",
        "incident_id": "INC-001", "service": "checkout-service", "now": "2026-12-15T10:40:00Z",
        "description": "Same symptoms; a retry storm keeps errors elevated after the pool is restored.",
        "config": {"checkout-service": {"db.pool.max_size": 20, "version": "v2.4.1"}},
        "health": {"checkout-service": _checkout_degraded()},
        "deployments": "checkout-pool",
        "rule": {"type": "pool", "healthy_min_pool": 80, "residual_error": 0.12},
    },
    "login-jwks": {
        "title": "Login failures after signing-key rotation",
        "incident_id": "INC-002", "service": "api-gateway", "now": "2026-12-08T14:26:00Z",
        "description": "Logged-in users receive HTTP 401 on every page.",
        "config": {"api-gateway": {"jwks_cache_age_h": 19, "known_kids": ["k-2026-11"], "version": "gw-3.8.2"},
                   "auth-service": {"signing_kid": "k-2026-12", "version": "auth-5.1.0"}},
        "health": {"api-gateway": {"status": "degraded", "error_rate": 0.46, "p95_latency_ms": 210, "db_conn_util": 0.0,
                                   "availability": 0.54}},
        "deployments": [
            {"deployment_id": "KEYROT-77", "kind": "config", "service": "auth-service", "at": "2026-12-08T14:00:00Z",
             "previous_version": "kid k-2026-11", "current_version": "kid k-2026-12",
             "diff": {"jwt.signing_kid": {"from": "k-2026-11", "to": "k-2026-12"}}, "source": "PR #318"},
        ],
        "rule": {"type": "jwks"},
    },
    "inventory-unconfirmed": {
        "title": "Inventory oversell with unconfirmed cause",
        "incident_id": "INC-003", "service": "inventory-service", "now": "2026-12-17T09:55:00Z",
        "description": "Customers received confirmations for out-of-stock items.",
        "config": {"inventory-service": {"inventory.async_reserve": True, "version": "inv-2.2.0"}},
        "health": {"inventory-service": {"status": "degraded", "error_rate": 0.003, "p95_latency_ms": 150,
                                         "db_conn_util": 0.41, "availability": 0.999}},
        "deployments": [],
        "rule": {"type": "none"},
    },
}

FAILURE_MODES = {"none", "transient", "permanent"}
INJECTABLE = {"inspect_service_health", "inspect_deployment_history", "search_incident_evidence",
              "retrieve_operational_runbook", "verify_service_recovery", "execute_approved_remediation"}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class ToolFailure(Exception):
    """Raised by simulated systems. `transient` failures may be retried; permanent ones may not."""

    def __init__(self, message: str, transient: bool, category: str):
        super().__init__(message)
        self.transient, self.category = transient, category


# --------------------------------------------------------------------------- persistence
class Simulator:
    _lock = threading.RLock()

    def __init__(self, path=None):
        self.path = path or get_agent_settings().simulator_db
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS sim_state (incident_key TEXT PRIMARY KEY, scenario_id TEXT, state TEXT,
                                                  updated_at TEXT);
            CREATE TABLE IF NOT EXISTS approvals (approval_id TEXT PRIMARY KEY, incident_key TEXT, thread_id TEXT,
                plan_version INTEGER, action_type TEXT, params TEXT, decision TEXT, approver TEXT, comment TEXT,
                status TEXT, created_at TEXT, consumed_at TEXT);
            CREATE TABLE IF NOT EXISTS receipts (action_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE,
                incident_key TEXT, thread_id TEXT, approval_id TEXT, action_type TEXT, params TEXT, status TEXT,
                before TEXT, after TEXT, error TEXT, executed_at TEXT);
            CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, thread_id TEXT,
                incident_key TEXT, kind TEXT, node TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS runs (thread_id TEXT PRIMARY KEY, incident_key TEXT, scenario_id TEXT,
                objective TEXT, status TEXT, stage TEXT, started_at TEXT, updated_at TEXT, agent_seconds REAL,
                approval_wait_seconds REAL, tool_calls INTEGER, summary TEXT);
            """)

    @contextmanager
    def _conn(self):
        with self._lock:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()

    # ---------------------------------------------------------------- scenario lifecycle
    def reset_scenario(self, scenario_id: str, incident_key: str | None = None,
                       failures: dict[str, dict] | None = None) -> str:
        """Explicit, user-initiated reset. Returns the incident key (one simulated environment per key)."""
        if scenario_id not in SCENARIOS:
            raise KeyError(f"unknown scenario {scenario_id}")
        sc = copy.deepcopy(SCENARIOS[scenario_id])
        if isinstance(sc["deployments"], str):
            sc["deployments"] = copy.deepcopy(SCENARIOS[sc["deployments"]]["deployments"])
        failures = failures or {}
        for tool, spec in failures.items():
            if tool not in INJECTABLE or spec.get("mode", "none") not in FAILURE_MODES:
                raise ValueError(f"invalid failure injection {tool}: {spec}")
        state = {"scenario_id": scenario_id, "incident_id": sc["incident_id"], "service": sc["service"],
                 "title": sc["title"], "description": sc["description"], "now": sc["now"], "config": sc["config"],
                 "health": sc["health"], "deployments": sc["deployments"], "rule": sc["rule"], "clock": 0,
                 "applied_actions": [], "recovered": False,
                 "failures": {t: {"mode": s.get("mode", "none"), "remaining": int(s.get("count", 1))}
                              for t, s in failures.items()}}
        key = incident_key or f"{sc['incident_id']}:{scenario_id}"
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO sim_state VALUES (?,?,?,?)", (key, scenario_id, json.dumps(state), now_iso()))
        return key

    def state(self, key: str) -> dict:
        with self._conn() as c:
            row = c.execute("SELECT state FROM sim_state WHERE incident_key=?", (key,)).fetchone()
        if not row:
            raise KeyError(f"no simulated incident {key}; reset a scenario first")
        return json.loads(row["state"])

    def _save(self, key: str, state: dict) -> None:
        with self._conn() as c:
            c.execute("UPDATE sim_state SET state=?, updated_at=? WHERE incident_key=?", (json.dumps(state), now_iso(), key))

    def maybe_fail(self, key: str, tool: str) -> None:
        """Deterministic failure injection: consumes the remaining transient failures for a tool."""
        st = self.state(key)
        spec = st.get("failures", {}).get(tool)
        if not spec or spec["mode"] == "none":
            return
        if spec["mode"] == "permanent":
            raise ToolFailure(f"{tool}: upstream system unavailable (injected permanent failure)", False, "unavailable")
        if spec["remaining"] > 0:
            spec["remaining"] -= 1
            self._save(key, st)
            raise ToolFailure(f"{tool}: request timed out (injected transient failure)", True, "timeout")

    def tick(self, key: str) -> int:
        st = self.state(key)
        st["clock"] += 1
        self._save(key, st)
        return st["clock"]

    # ---------------------------------------------------------------- state mutation (remediation only)
    def apply_action(self, key: str, action_type: str, params: dict) -> tuple[dict, dict]:
        """Mutate simulated state and recompute health with the scenario rule. Returns (before, after)."""
        st = self.state(key)
        before = copy.deepcopy({"config": st["config"], "health": st["health"]})
        svc = params["service"]
        if action_type == "restore_config":
            st["config"].setdefault(svc, {})[params["property"]] = params["value"]
        elif action_type == "rollback_deployment":
            st["config"].setdefault(svc, {})["version"] = params["target_version"]
        elif action_type == "restart_service":
            if st["rule"]["type"] == "jwks" and svc == "api-gateway":
                st["config"][svc]["jwks_cache_age_h"] = 0
                st["config"][svc]["known_kids"] = ["k-2026-11", "k-2026-12"]
        else:
            raise ValueError(f"unsupported action {action_type}")
        st["applied_actions"].append({"action_type": action_type, "params": params, "at": now_iso()})
        self._recompute(st)
        self._save(key, st)
        return before, {"config": st["config"], "health": st["health"]}

    @staticmethod
    def _recompute(st: dict) -> None:
        rule, svc = st["rule"], st["service"]
        h = st["health"][svc]
        if rule["type"] == "pool":
            pool = st["config"][svc]["db.pool.max_size"]
            if pool >= rule["healthy_min_pool"]:
                resid = rule["residual_error"]
                h.update(error_rate=round(0.004 + resid, 3), db_conn_util=0.64,
                         p95_latency_ms=420 if resid == 0 else 4200, availability=round(0.996 - resid, 3),
                         status="healthy" if resid == 0 else "degraded")
        elif rule["type"] == "jwks":
            gw = st["config"]["api-gateway"]
            if st["config"]["auth-service"]["signing_kid"] in gw["known_kids"]:
                h.update(status="healthy", error_rate=0.005, availability=0.995)
        st["recovered"] = h["status"] == "healthy"

    # ---------------------------------------------------------------- governance records
    def record_approval(self, rec: dict) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rec["approval_id"], rec["incident_key"], rec["thread_id"], rec["plan_version"],
                       rec["action_type"], json.dumps(rec["params"], sort_keys=True, separators=(",", ":")), rec["decision"],
                       rec.get("approver", "human"), rec.get("comment", ""), rec["status"], now_iso(), None))

    def approval(self, approval_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
        return dict(row) if row else None

    def invalidate_approvals(self, thread_id: str, reason: str) -> int:
        with self._conn() as c:
            cur = c.execute("UPDATE approvals SET status='invalidated', comment=comment || ? WHERE thread_id=? "
                            "AND status='active'", (f" [invalidated: {reason}]", thread_id))
            return cur.rowcount

    def consume_approval(self, approval_id: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE approvals SET status='consumed', consumed_at=? WHERE approval_id=?", (now_iso(), approval_id))

    def receipt_by_key(self, idem_key: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM receipts WHERE idempotency_key=?", (idem_key,)).fetchone()
        return dict(row) if row else None

    def save_receipt(self, r: dict) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO receipts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (r["action_id"], r["idempotency_key"], r["incident_key"], r["thread_id"], r["approval_id"],
                       r["action_type"], json.dumps(r["params"], sort_keys=True, separators=(",", ":")), r["status"],
                       json.dumps(r.get("before")), json.dumps(r.get("after")), r.get("error"), r["executed_at"]))

    def receipts(self, incident_key: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM receipts", ()
        if incident_key:
            q, args = q + " WHERE incident_key=?", (incident_key,)
        with self._conn() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY executed_at", args)]

    # ---------------------------------------------------------------- audit + run history
    def audit(self, thread_id: str, incident_key: str, kind: str, node: str, detail: dict) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO audit (ts, thread_id, incident_key, kind, node, detail) VALUES (?,?,?,?,?,?)",
                      (now_iso(), thread_id, incident_key, kind, node, json.dumps(detail, default=str)))

    def audit_log(self, thread_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM audit WHERE thread_id=? ORDER BY seq", (thread_id,)).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]

    def upsert_run(self, **run) -> None:
        with self._conn() as c:
            existing = c.execute("SELECT thread_id FROM runs WHERE thread_id=?", (run["thread_id"],)).fetchone()
            if existing:
                sets = ", ".join(f"{k}=?" for k in run if k != "thread_id")
                c.execute(f"UPDATE runs SET {sets}, updated_at=? WHERE thread_id=?",
                          (*[v for k, v in run.items() if k != "thread_id"], now_iso(), run["thread_id"]))
            else:
                cols = ["thread_id", "incident_key", "scenario_id", "objective", "status", "stage", "started_at",
                        "updated_at", "agent_seconds", "approval_wait_seconds", "tool_calls", "summary"]
                vals = {**{k: None for k in cols}, **run, "started_at": now_iso(), "updated_at": now_iso()}
                c.execute(f"INSERT INTO runs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                          [vals[k] for k in cols])

    def runs(self) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY started_at DESC")]


_SIM: Simulator | None = None


def get_simulator() -> Simulator:
    global _SIM
    if _SIM is None or _SIM.path != get_agent_settings().simulator_db:
        _SIM = Simulator()
    return _SIM


def elapsed(t0: float) -> float:
    return round(time.perf_counter() - t0, 3)
