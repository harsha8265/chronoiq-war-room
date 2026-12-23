"""ChronoIQ War Room agent-facing tools (six total).

1. search_incident_evidence        READ ONLY            (tools.search_incident_evidence: Week 2 temporal GraphRAG)
2. inspect_infrastructure          READ ONLY            health, config, deployments, topology and impact analysis
3. retrieve_operational_runbook    READ ONLY            (tools.retrieve_operational_runbook)
4. simulate_remediation_strategy   NON-MUTATING         isolated what-if on an immutable snapshot
5. execute_approved_remediation    STATE CHANGING       (tools.execute_approved_remediation + strategy/version binding)
6. verify_service_recovery         READ ONLY            multi-service verification against the twin's live state
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from digital_twin import engine
from digital_twin.simulation import Snapshot, Strategy, impact_analysis, simulate, state_hash, take_snapshot
from digital_twin.topology import DEPENDENCIES, SERVICES, TOPOLOGY_VERSION
from incident_commander import tools as T
from incident_commander.simulator import ToolFailure
from incident_commander.tools import Ctx, ToolResult, _run, load_runbooks

search_incident_evidence = T.search_incident_evidence
retrieve_operational_runbook = T.retrieve_operational_runbook
execute_approved_remediation = T.execute_approved_remediation


class InfraArgs(BaseModel):
    services: list[str] | None = Field(default=None, description="Optional subset of services; default all")


def _infra(sim, ctx, services: list[str] | None = None):
    st = sim.state(ctx.incident_key)
    unknown = [s for s in (services or []) if s not in SERVICES]
    if unknown:
        raise KeyError(f"unknown services {unknown}")
    clock = sim.tick(ctx.incident_key)
    scope = services or sorted(SERVICES)
    from models.timeutil import to_ts
    deps = [d for d in st["deployments"] if to_ts(d["at"]) <= to_ts(st["now"])]
    data = {"observed_at": st["now"], "simulator_clock": clock, "topology_version": st.get("topology_version", TOPOLOGY_VERSION),
            "infra_version": state_hash(st["config"], st.get("conditions", {})),
            "health": {s: st["health"][s] for s in scope}, "config": {s: st["config"].get(s, {}) for s in scope},
            "deployments": deps, "dependencies": [list(e) for e in DEPENDENCIES],
            "impact": impact_analysis(st["health"]), "counts": engine.counts(st["health"])}
    return data, [f"metrics:{s}@clock{clock}" for s in scope] + [d["deployment_id"] for d in deps]


def inspect_infrastructure(ctx: Ctx, services: list[str] | None = None, sim=None) -> ToolResult:
    return _run("inspect_infrastructure", "read_only", ctx, _infra, {"services": services}, sim)


class SimulateArgs(BaseModel):
    strategy: dict[str, Any]
    snapshot: dict[str, Any]


def _simulate(sim, ctx, strategy: dict, snapshot: dict):
    snap, strat = Snapshot(**snapshot), Strategy(**strategy)
    if snap.incident_key != ctx.incident_key:
        raise ValueError("snapshot belongs to a different incident")
    live_before = sim.state(ctx.incident_key)
    v_before = state_hash(live_before["config"], live_before.get("conditions", {}))
    res = simulate(snap, strat)
    live_after = sim.state(ctx.incident_key)
    if state_hash(live_after["config"], live_after.get("conditions", {})) != v_before:   # isolation guard
        raise ToolFailure("active infrastructure changed during simulation", False, "isolation_violation")
    if res.status != "completed":
        raise ToolFailure(f"simulation failed: {res.error}", False, "simulation_failed")
    return res.model_dump(), [res.simulation_id, snap.snapshot_id]


def simulate_remediation_strategy(ctx: Ctx, strategy: Strategy, snapshot: Snapshot, sim=None) -> ToolResult:
    """Non-mutating: classified separately from read-only and state-changing tools."""
    return _run("simulate_remediation_strategy", "read_only", ctx, _simulate,
                {"strategy": strategy.model_dump(), "snapshot": snapshot.model_dump()}, sim)


def snapshot_active(sim, incident_key: str) -> Snapshot:
    return take_snapshot(incident_key, sim.state(incident_key))


class VerifyAllArgs(BaseModel):
    runbook_id: str
    baseline_unhealthy: list[str]
    projected: dict[str, Any] = Field(default_factory=dict)


def _verify_all(sim, ctx, runbook_id: str, baseline_unhealthy: list[str], projected: dict):
    rb = load_runbooks().get(runbook_id)
    if not rb:
        raise KeyError(f"unknown runbook {runbook_id}")
    st = sim.state(ctx.incident_key)
    health = st["health"]
    crit = rb["verification"]
    checks = []
    primary = crit["service"]
    h = health[primary]
    for metric, key, op in (("error_rate", "max_error_rate", "<="), ("db_conn_util", "max_db_conn_util", "<="),
                            ("p95_latency_ms", "max_p95_latency_ms", "<=")):
        if key in crit:
            checks.append({"service": primary, "metric": metric, "value": h[metric], "threshold": f"{op} {crit[key]}",
                           "passed": h[metric] <= crit[key]})
    checks.append({"service": primary, "metric": "status", "value": h["status"], "threshold": "== healthy",
                   "passed": h["status"] == crit["required_status"]})
    internal = [s for s in baseline_unhealthy if SERVICES[s]["type"] != "external"]
    external = [s for s in baseline_unhealthy if SERVICES[s]["type"] == "external"]
    for s in internal:
        if s != primary:
            checks.append({"service": s, "metric": "status", "value": health[s]["status"], "threshold": "== healthy",
                           "passed": health[s]["status"] == "healthy"})
    recovered = [s for s in internal if health[s]["status"] == "healthy"]
    still = [s for s in internal if health[s]["status"] != "healthy"]
    secondary = [s for s in engine.unhealthy(health) if s not in baseline_unhealthy]   # new failures
    all_pass = all(c["passed"] for c in checks) and not secondary
    outcome = "recovered" if all_pass else ("partial" if recovered else "not_recovered")
    agreement = None
    if projected:
        proj_unhealthy = sorted(s for s, m in projected.items() if m["status"] != "healthy")
        agreement = proj_unhealthy == engine.unhealthy(health)
    clock = sim.tick(ctx.incident_key)
    return ({"verified": all_pass, "outcome": outcome, "service": primary, "checks": checks,
             "recovered_services": recovered, "remaining_unhealthy": still, "secondary_failures": secondary,
             "external_outside_control": [s for s in external if health[s]["status"] != "healthy"],
             "current_metrics": engine.summarize_metrics(health), "projection_agreement": agreement,
             "remaining_anomalies": [f"{c['service']} {c['metric']}={c['value']} (needs {c['threshold']})"
                                     for c in checks if not c["passed"]] + [f"new failure: {s}" for s in secondary],
             "escalation_recommended": not all_pass},
            [f"metrics:all@clock{clock}", runbook_id])


def verify_service_recovery(ctx: Ctx, runbook_id: str, baseline_unhealthy: list[str], projected: dict | None = None,
                            sim=None) -> ToolResult:
    return _run("verify_service_recovery", "read_only", ctx, _verify_all,
                {"runbook_id": runbook_id, "baseline_unhealthy": baseline_unhealthy, "projected": projected or {}}, sim)


TOOL_CLASSIFICATION = {"search_incident_evidence": "read_only", "inspect_infrastructure": "read_only",
                       "retrieve_operational_runbook": "read_only", "simulate_remediation_strategy": "non_mutating_simulation",
                       "execute_approved_remediation": "state_changing", "verify_service_recovery": "read_only"}
