"""Deterministic, rule-based infrastructure health engine (simplified SYNTHETIC model, not validated
against real systems).

Inputs: per-service configuration, scenario conditions (e.g. an external outage) and the set of
services currently restarting. Output: health metrics and status for every service.

Propagation is computed by explicit operational rules combined with the dependency graph, iterated
to a fixed point (bounded by MAX_PASSES) so that cyclic dependencies converge. Structural
connectivity alone never causes a failure: only the rules below do.
"""
from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel, Field

from digital_twin.topology import SERVICES

MAX_PASSES = 6
STATUS_RANK = {"healthy": 0, "degraded": 1, "critical": 2}
DB_DEMAND = 64  # concurrent orders-db connections needed at current load (pool 100 -> 64% utilisation)


class ServiceHealth(BaseModel):
    status: str = "healthy"
    error_rate: float = 0.0
    p95_latency_ms: float = 0.0
    availability: float = 1.0
    db_conn_util: float = 0.0
    queue_backlog: int = 0
    sync_lag_s: float = 0.0


def classify(h: dict, service: str) -> str:
    """Status thresholds (documented and deterministic)."""
    if h["availability"] < 0.8 or h["error_rate"] >= 0.2 or h["queue_backlog"] >= 8000:
        return "critical"
    if (h["error_rate"] >= 0.01 or h["db_conn_util"] >= 0.95 or h["queue_backlog"] >= 1000 or h["sync_lag_s"] >= 60
            or h["p95_latency_ms"] >= max(1000, 5 * SERVICES[service]["base"]["p95_latency_ms"])):
        return "degraded"
    return "healthy"


def _base(service: str) -> dict:
    b = SERVICES[service]["base"]
    return ServiceHealth(error_rate=b["error_rate"], p95_latency_ms=b["p95_latency_ms"]).model_dump()


def _down() -> dict:
    return ServiceHealth(status="critical", error_rate=1.0, p95_latency_ms=0, availability=0.0).model_dump()


def compute_health(config: dict, conditions: dict, restarting: set[str] | None = None) -> dict[str, dict]:
    restarting = restarting or set()
    prev: dict[str, dict] = {s: _base(s) for s in SERVICES}
    for _ in range(MAX_PASSES):
        cur = _one_pass(config, conditions, restarting, prev)
        for s, h in cur.items():
            h["status"] = classify(h, s)
            h["availability"] = round(h["availability"], 3)
            h["error_rate"] = round(h["error_rate"], 3)
        if cur == prev:
            break
        prev = cur
    return cur


def _one_pass(config: dict, cond: dict, restarting: set[str], prev: dict[str, dict]) -> dict[str, dict]:
    h = {s: _base(s) for s in SERVICES}
    co = config.get("checkout-service", {})
    pool = co.get("db.pool.max_size", 100)
    util = min(1.0, round(DB_DEMAND / max(pool, 1), 2))
    saturated = util >= 0.95
    db_down = "orders-db" in restarting

    # orders-db: connection saturation from the checkout pool configuration
    if db_down:
        h["orders-db"] = _down()
    else:
        h["orders-db"].update(db_conn_util=util, p95_latency_ms=2100 if saturated else 12)

    # payflow-gateway: external dependency
    if cond.get("payflow_outage"):
        h["payflow-gateway"].update(error_rate=0.55, availability=0.45, p95_latency_ms=12000)

    # payment-service: depends on payflow (unless failed over), the queue and orders-db
    processor = config.get("payment-service", {}).get("processor", "primary")
    if "payment-service" in restarting:
        h["payment-service"] = _down()
    elif cond.get("payflow_outage") and processor == "primary":
        h["payment-service"].update(error_rate=0.62, p95_latency_ms=9000, availability=0.38)
    elif saturated or db_down:
        h["payment-service"].update(error_rate=0.03, p95_latency_ms=1800)

    # order-queue: backlog grows when its consumer (payment) or the database is impaired (cycle with payment)
    pay_prev = prev["payment-service"]
    if pay_prev["error_rate"] >= 0.2 or pay_prev["availability"] < 0.8:
        h["order-queue"].update(queue_backlog=9200, p95_latency_ms=4000)
    elif saturated or db_down:
        h["order-queue"].update(queue_backlog=4300, p95_latency_ms=1500)
    else:
        h["order-queue"].update(queue_backlog=120)

    # inventory-service: synchronisation lags behind a saturated database
    if "inventory-service" in restarting:
        h["inventory-service"] = _down()
    elif saturated or db_down:
        h["inventory-service"].update(error_rate=0.02, p95_latency_ms=1500, sync_lag_s=340)
    elif cond.get("inventory_integrity_issue"):
        h["inventory-service"].update(error_rate=0.011)

    # checkout-service: database, payment and retry-storm effects
    if "checkout-service" in restarting:
        h["checkout-service"] = _down()
    else:
        c = h["checkout-service"]
        c["db_conn_util"] = util
        if db_down:
            c.update(error_rate=0.5, p95_latency_ms=30000, availability=0.5)
        elif saturated:
            c.update(error_rate=0.31, p95_latency_ms=30000, availability=0.69)
        elif cond.get("retry_storm") and co.get("payment_retries", 0) > 0:
            c.update(error_rate=0.124, p95_latency_ms=4200, availability=0.876)
        if prev["payment-service"]["error_rate"] >= 0.2:
            c.update(error_rate=min(1.0, c["error_rate"] + 0.18), p95_latency_ms=max(c["p95_latency_ms"], 2500),
                     availability=round(min(c["availability"], 1 - c["error_rate"] - 0.18), 3))

    # api-gateway: JWKS key mismatch or errors passed through from checkout (about half of traffic)
    gw, auth = config.get("api-gateway", {}), config.get("auth-service", {})
    if "api-gateway" in restarting:
        h["api-gateway"] = _down()
    elif auth.get("jwt.signing_kid") and auth["jwt.signing_kid"] not in gw.get("known_kids", [auth["jwt.signing_kid"]]):
        h["api-gateway"].update(error_rate=0.46, availability=0.54, p95_latency_ms=210)
    else:
        ck = prev["checkout-service"]
        g = h["api-gateway"]
        g.update(error_rate=min(1.0, 0.004 + 0.5 * ck["error_rate"]),
                 p95_latency_ms=120 if ck["error_rate"] < 0.01 else 800)
        g["availability"] = round(1 - g["error_rate"], 3)

    if "auth-service" in restarting:
        h["auth-service"] = _down()
    return h


# --------------------------------------------------------------------------- actions
ACTION_TIMELINE = {  # step at which the action takes effect; restarts/deploys make the target unavailable first
    "restore_config": 1, "failover_payment_processor": 1, "restart_service": 2, "rollback_deployment": 2,
}


def apply_action(config: dict, conditions: dict, action_type: str, params: dict) -> tuple[dict, dict]:
    """Return the post-action (config, conditions). Pure function: inputs are not modified."""
    cfg, cond = copy.deepcopy(config), copy.deepcopy(conditions)
    svc = params["service"]
    if action_type == "restore_config":
        cfg.setdefault(svc, {})[params["property"]] = params["value"]
    elif action_type == "rollback_deployment":
        cfg.setdefault(svc, {})["version"] = params["target_version"]
        if svc == "checkout-service" and params["target_version"] == "v2.4.0":
            cfg[svc]["payment_retries"] = 0   # the v2.4.1 code change being rolled back
    elif action_type == "restart_service":
        if svc == "api-gateway" and cfg.get("auth-service", {}).get("jwt.signing_kid"):
            kids = set(cfg[svc].get("known_kids", []))
            cfg[svc]["known_kids"] = sorted(kids | {cfg["auth-service"]["jwt.signing_kid"]})  # JWKS refreshed on start
    elif action_type == "failover_payment_processor":
        cfg.setdefault(svc, {})["processor"] = params["processor"]
    else:
        raise ValueError(f"unsupported action {action_type}")
    return cfg, cond


def worse(a: str, b: str) -> bool:
    return STATUS_RANK[a] > STATUS_RANK[b]


def counts(health: dict[str, dict]) -> dict[str, int]:
    out = {"healthy": 0, "degraded": 0, "critical": 0}
    for h in health.values():
        out[h["status"]] += 1
    return out


def unhealthy(health: dict[str, dict]) -> list[str]:
    return sorted(s for s, h in health.items() if h["status"] != "healthy")


def summarize_metrics(health: dict[str, dict], services: list[str] | None = None) -> dict[str, Any]:
    keys = ("status", "error_rate", "p95_latency_ms", "db_conn_util", "queue_backlog", "sync_lag_s")
    return {s: {k: health[s][k] for k in keys} for s in (services or sorted(health))}
