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

from digital_twin import engine
from digital_twin.topology import SERVICES, TOPOLOGY_VERSION
from incident_commander.settings import get_agent_settings

# --------------------------------------------------------------------------- scenarios
def _cfg(pool=100, retries=3, version="v2.4.1", processor="primary", gw_kids=("k-2026-11",), kid="k-2026-11"):
    return {"checkout-service": {"db.pool.max_size": pool, "payment_retries": retries, "version": version},
            "payment-service": {"processor": processor, "version": "pay-3.2.0"},
            "api-gateway": {"known_kids": list(gw_kids), "jwks_cache_age_h": 2, "version": "gw-3.8.2"},
            "auth-service": {"jwt.signing_kid": kid, "version": "auth-5.1.0"},
            "inventory-service": {"version": "inv-2.2.0"}, "orders-db": {"version": "pg-15.4"},
            "order-queue": {"version": "mq-1.9"}, "payflow-gateway": {"provider": "PayFlow"}}


CHECKOUT_DEPLOYS = [
    {"deployment_id": "CFG-9931", "kind": "config", "service": "checkout-service", "at": "2026-12-15T09:00:00Z",
     "previous_version": "config@1187", "current_version": "config@1188",
     "diff": {"db.pool.max_size": {"from": 100, "to": 20}}, "source": "PR #482"},
    {"deployment_id": "DEPLOY-v2.4.1", "kind": "code", "service": "checkout-service", "at": "2026-12-15T10:00:00Z",
     "previous_version": "v2.4.0", "current_version": "v2.4.1",
     "diff": {"payment_retries": {"from": 0, "to": 3}}, "source": "release notes"},
]

# Scenarios = initial digital-twin configuration + conditions. Health is COMPUTED by the engine.
SCENARIOS: dict[str, dict[str, Any]] = {
    "checkout-pool": {
        "title": "Cascading checkout outage after DB pool reduction", "incident_id": "INC-001",
        "service": "checkout-service", "now": "2026-12-15T10:40:00Z",
        "description": "Checkout requests time out; payment backlog, inventory sync delay and gateway errors follow.",
        "config": _cfg(pool=20), "conditions": {}, "deployments": CHECKOUT_DEPLOYS},
    "checkout-pool-retry-storm": {
        "title": "Cascading checkout outage with retry storm", "incident_id": "INC-001",
        "service": "checkout-service", "now": "2026-12-15T10:40:00Z",
        "description": "Same symptoms; v2.4.1 payment retries keep checkout degraded after the pool is fixed.",
        "config": _cfg(pool=20), "conditions": {"retry_storm": True}, "deployments": CHECKOUT_DEPLOYS},
    "payment-outage": {
        "title": "Independent payment processor outage", "incident_id": "INC-004",
        "service": "payment-service", "now": "2026-12-19T16:05:00Z",
        "description": "Payments fail and the order queue backs up; checkout and the gateway show errors.",
        "config": _cfg(), "conditions": {"payflow_outage": True}, "deployments": []},
    "multi-failure": {
        "title": "Simultaneous DB pool reduction and payment processor outage", "incident_id": "INC-001",
        "service": "checkout-service", "now": "2026-12-15T10:40:00Z",
        "description": "Two independent faults overlap: database saturation and an external payment outage.",
        "config": _cfg(pool=20), "conditions": {"payflow_outage": True}, "deployments": CHECKOUT_DEPLOYS},
    "checkout-pool-early": {
        "title": "Cascading checkout outage, investigated early (before the 10:35 evidence)", "incident_id": "INC-001",
        "service": "checkout-service", "now": "2026-12-15T10:28:00Z",
        "description": "Checkout times out; an engineer suspects the payment gateway. Later evidence may correct this.",
        "config": _cfg(pool=20), "conditions": {}, "deployments": CHECKOUT_DEPLOYS},
    "login-jwks": {
        "title": "Login failures after signing-key rotation", "incident_id": "INC-002", "service": "api-gateway",
        "now": "2026-12-08T14:26:00Z", "description": "Logged-in users receive HTTP 401 on every page.",
        "config": _cfg(gw_kids=("k-2026-11",), kid="k-2026-12"), "conditions": {},
        "deployments": [{"deployment_id": "KEYROT-77", "kind": "config", "service": "auth-service",
                         "at": "2026-12-08T14:00:00Z", "previous_version": "kid k-2026-11",
                         "current_version": "kid k-2026-12",
                         "diff": {"jwt.signing_kid": {"from": "k-2026-11", "to": "k-2026-12"}}, "source": "PR #318"}]},
    "inventory-unconfirmed": {
        "title": "Inventory oversell with unconfirmed cause", "incident_id": "INC-003", "service": "inventory-service",
        "now": "2026-12-17T09:55:00Z", "description": "Customers received confirmations for out-of-stock items.",
        "config": {**_cfg(), "inventory-service": {"version": "inv-2.2.0", "inventory.async_reserve": True}},
        "conditions": {"inventory_integrity_issue": True}, "deployments": []},
}

CONDITIONS = ("payflow_outage", "retry_storm", "inventory_integrity_issue")
FAILURE_MODES = {"none", "transient", "permanent"}
INJECTABLE = {"inspect_infrastructure", "simulate_remediation_strategy", "inspect_service_health", "inspect_deployment_history", "search_incident_evidence",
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
                status TEXT, created_at TEXT, consumed_at TEXT, strategy_id TEXT, infra_version TEXT);
            CREATE TABLE IF NOT EXISTS receipts (action_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE,
                incident_key TEXT, thread_id TEXT, approval_id TEXT, action_type TEXT, params TEXT, status TEXT,
                before TEXT, after TEXT, error TEXT, executed_at TEXT);
            CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, thread_id TEXT,
                incident_key TEXT, kind TEXT, node TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS runs (thread_id TEXT PRIMARY KEY, incident_key TEXT, scenario_id TEXT,
                objective TEXT, status TEXT, stage TEXT, started_at TEXT, updated_at TEXT, agent_seconds REAL,
                approval_wait_seconds REAL, tool_calls INTEGER, summary TEXT);
            """)
            cols = {r[1] for r in c.execute("PRAGMA table_info(approvals)")}
            for col in ("strategy_id", "infra_version"):
                if col not in cols:   # migrate databases created before the War Room upgrade
                    c.execute(f"ALTER TABLE approvals ADD COLUMN {col} TEXT")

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
        failures = failures or {}
        for tool, spec in failures.items():
            if tool not in INJECTABLE or spec.get("mode", "none") not in FAILURE_MODES:
                raise ValueError(f"invalid failure injection {tool}: {spec}")
        health = engine.compute_health(sc["config"], sc["conditions"])
        state = {"scenario_id": scenario_id, "incident_id": sc["incident_id"], "service": sc["service"],
                 "title": sc["title"], "description": sc["description"], "now": sc["now"], "config": sc["config"],
                 "conditions": sc["conditions"], "health": health, "deployments": sc["deployments"],
                 "topology_version": TOPOLOGY_VERSION, "baseline_unhealthy": engine.unhealthy(health),
                 "clock": 0, "applied_actions": [], "external_changes": [], "recovered": False,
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
        """Mutate the ACTIVE simulated state via the twin engine's action model. Returns (before, after)."""
        st = self.state(key)
        before = copy.deepcopy({"config": st["config"], "health": st["health"]})
        st["config"], st["conditions"] = engine.apply_action(st["config"], st.get("conditions", {}), action_type, params)
        st["applied_actions"].append({"action_type": action_type, "params": params, "at": now_iso()})
        self._recompute(st)
        self._save(key, st)
        return before, {"config": st["config"], "health": st["health"]}

    def external_change(self, key: str, service: str, prop: str, value) -> None:
        """A change made outside the agent (e.g. another engineer or an autoscaler). Used to test stale approvals."""
        st = self.state(key)
        st["config"].setdefault(service, {})[prop] = value
        st["external_changes"].append({"service": service, "property": prop, "value": value, "at": now_iso()})
        self._recompute(st)
        self._save(key, st)

    def advance_knowledge(self, key: str, new_now: str) -> None:
        """New evidence becomes observable: move the incident's knowledge cutoff forward (never backward).
        Infrastructure is unchanged; the workflow must re-verify its diagnosis before executing an approved plan."""
        st = self.state(key)
        if datetime.strptime(new_now, "%Y-%m-%dT%H:%M:%SZ") <= datetime.strptime(st["now"], "%Y-%m-%dT%H:%M:%SZ"):
            raise ValueError(f"knowledge cutoff can only move forward ({st['now']} -> {new_now})")
        st.setdefault("knowledge_changes", []).append({"from": st["now"], "to": new_now, "at": now_iso()})
        st["now"] = new_now
        self._save(key, st)

    def external_condition(self, key: str, condition: str, value: bool) -> None:
        """A new fault that appears outside the agent's control (e.g. the payment processor goes down mid-incident)."""
        if condition not in CONDITIONS:
            raise ValueError(f"unknown condition {condition}")
        st = self.state(key)
        st.setdefault("conditions", {})[condition] = value
        st["external_changes"].append({"condition": condition, "value": value, "at": now_iso()})
        self._recompute(st)
        self._save(key, st)

    @staticmethod
    def _recompute(st: dict) -> None:
        st["health"] = engine.compute_health(st["config"], st.get("conditions", {}))
        internal = [s for s in st.get("baseline_unhealthy", []) if SERVICES[s]["type"] != "external"]
        st["recovered"] = all(st["health"][s]["status"] == "healthy" for s in internal)

    # ---------------------------------------------------------------- governance records
    def record_approval(self, rec: dict) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO approvals (approval_id, incident_key, thread_id, plan_version, action_type, params, "
                      "decision, approver, comment, status, created_at, consumed_at, strategy_id, infra_version) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rec["approval_id"], rec["incident_key"], rec["thread_id"], rec["plan_version"],
                       rec["action_type"], json.dumps(rec["params"], sort_keys=True, separators=(",", ":")), rec["decision"],
                       rec.get("approver", "human"), rec.get("comment", ""), rec["status"], now_iso(), None,
                       rec.get("strategy_id"), rec.get("infra_version")))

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
