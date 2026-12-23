"""Immutable infrastructure snapshots, isolated what-if simulation and impact / blast-radius analysis.

Simulations NEVER touch the active simulator: they deep-copy a frozen snapshot, apply the candidate
action to the copy, and run the deterministic engine over a bounded horizon of discrete steps.
Results are a pure function of (snapshot, strategy), so they are reproducible and order independent.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from digital_twin import engine
from digital_twin.topology import SERVICES, TOPOLOGY_VERSION, build_topology, dependencies, dependents

HORIZON = 4  # simulation steps (1 step = one control interval of the synthetic model)
ASSUMPTIONS = ["Synthetic rule-based model; metrics come from fixed rules, not production data",
               "Load is constant over the horizon", "Actions complete within their modelled step"]
LIMITATIONS = ["Not validated against real infrastructure",
               "Execution in the sandbox uses the same rules, so agreement does not prove real-world accuracy"]


def state_hash(config: dict, conditions: dict) -> str:
    raw = json.dumps({"config": config, "conditions": conditions}, sort_keys=True, default=str)
    return "v-" + hashlib.sha256(raw.encode()).hexdigest()[:12]


class Snapshot(BaseModel):
    model_config = ConfigDict(frozen=True)
    snapshot_id: str
    incident_key: str
    infra_version: str          # hash of config + conditions (changes whenever active state changes)
    topology_version: str
    config: dict[str, Any]
    conditions: dict[str, Any]
    health: dict[str, dict]
    simulated_time: str
    taken_at: float


def take_snapshot(incident_key: str, state: dict) -> Snapshot:
    cfg, cond = copy.deepcopy(state["config"]), copy.deepcopy(state.get("conditions", {}))
    return Snapshot(snapshot_id=f"SNAP-{uuid.uuid4().hex[:8]}", incident_key=incident_key,
                    infra_version=state_hash(cfg, cond), topology_version=TOPOLOGY_VERSION, config=cfg,
                    conditions=cond, health=engine.compute_health(cfg, cond), simulated_time=state.get("now", ""),
                    taken_at=time.time())


class Strategy(BaseModel):
    strategy_id: str
    name: str
    action_type: str
    params: dict[str, Any]
    runbook_id: str
    target_services: list[str] = Field(default_factory=list)
    rationale: str = ""
    supporting_evidence: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    expected_effect: str = ""
    risks: list[str] = Field(default_factory=list)
    verification: dict[str, Any] = Field(default_factory=dict)
    plan_version: int = 1


class SimulationResult(BaseModel):
    simulation_id: str
    strategy_id: str
    snapshot_id: str
    baseline_version: str
    status: str                                  # completed | failed
    error: str | None = None
    initial_metrics: dict[str, dict] = Field(default_factory=dict)
    projected_metrics: dict[str, dict] = Field(default_factory=dict)
    timeline: list[dict[str, str]] = Field(default_factory=list)  # per-step status of every service
    affected_at_baseline: list[str] = Field(default_factory=list)
    projected_recovered: list[str] = Field(default_factory=list)
    remaining_degraded: list[str] = Field(default_factory=list)
    newly_disrupted: list[str] = Field(default_factory=list)     # worse than baseline at some step
    blast_radius: list[str] = Field(default_factory=list)        # structural exposure of the action
    direct_targets: list[str] = Field(default_factory=list)
    indirect_exposure: list[str] = Field(default_factory=list)
    recovery_ratio: float = 0.0                                  # recovered / affected_at_baseline
    recovery_steps: int | None = None                            # first step with all baseline-affected healthy
    critical_restored: bool = False
    disruption_service_steps: int = 0                            # sum over steps of services worse than baseline
    assumptions: list[str] = Field(default_factory=lambda: list(ASSUMPTIONS))
    limitations: list[str] = Field(default_factory=lambda: list(LIMITATIONS))
    duration_ms: float = 0.0


def simulate(snapshot: Snapshot, strategy: Strategy, horizon: int = HORIZON) -> SimulationResult:
    t0 = time.perf_counter()
    sim_id = f"SIM-{hashlib.sha256((snapshot.infra_version + strategy.strategy_id + json.dumps(strategy.params, sort_keys=True)).encode()).hexdigest()[:10]}"
    base_health = snapshot.health
    affected = engine.unhealthy(base_health)
    g = build_topology()
    try:
        cfg0, cond0 = copy.deepcopy(snapshot.config), copy.deepcopy(snapshot.conditions)  # isolation
        cfg1, cond1 = engine.apply_action(cfg0, cond0, strategy.action_type, strategy.params)
        effect_step = engine.ACTION_TIMELINE.get(strategy.action_type, 1)
        target = strategy.params["service"]
        timeline, disruption, newly = [], 0, set()
        final = base_health
        for step in range(1, horizon + 1):
            if step < effect_step:   # restart / deploy in progress: target unavailable, config not yet applied
                h = engine.compute_health(cfg0, cond0, restarting={target})
            else:
                h = engine.compute_health(cfg1, cond1)
            timeline.append({s: h[s]["status"] for s in sorted(h)})
            worse_now = [s for s in h if engine.worse(h[s]["status"], base_health[s]["status"])]
            disruption += len(worse_now)
            newly |= set(worse_now)
            final = h
        recovered = [s for s in affected if final[s]["status"] == "healthy"]
        remaining = engine.unhealthy(final)
        rec_step = next((i + 1 for i, row in enumerate(timeline) if all(row[s] == "healthy" for s in affected)), None)
        critical = [s for s in affected if SERVICES[s]["critical"]]
        res = SimulationResult(
            simulation_id=sim_id, strategy_id=strategy.strategy_id, snapshot_id=snapshot.snapshot_id,
            baseline_version=snapshot.infra_version, status="completed",
            initial_metrics=engine.summarize_metrics(base_health), projected_metrics=engine.summarize_metrics(final),
            timeline=timeline, affected_at_baseline=affected, projected_recovered=sorted(recovered),
            remaining_degraded=remaining, newly_disrupted=sorted(newly),
            blast_radius=sorted({target} | dependents(g, target)), direct_targets=[target],
            indirect_exposure=sorted(dependents(g, target)),
            recovery_ratio=round(len(recovered) / len(affected), 3) if affected else 1.0,
            recovery_steps=rec_step, critical_restored=all(final[s]["status"] == "healthy" for s in critical),
            disruption_service_steps=disruption)
    except Exception as e:  # failed simulation is reported, never fabricated
        res = SimulationResult(simulation_id=sim_id, strategy_id=strategy.strategy_id, snapshot_id=snapshot.snapshot_id,
                               baseline_version=snapshot.infra_version, status="failed", error=f"{type(e).__name__}: {e}")
    res.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return res


def impact_analysis(health: dict[str, dict]) -> dict[str, Any]:
    """Direct (probable origin) vs indirect (downstream) impact, from current health + topology.
    A degraded service is a probable origin if none of its own dependencies is unhealthy."""
    g = build_topology()
    bad = set(engine.unhealthy(health))
    origins = sorted(s for s in bad if not (dependencies(g, s) & bad) or s == "orders-db" and health[s]["db_conn_util"] >= 0.95)
    # cycle-aware: a service whose only unhealthy dependencies are in a cycle with it can still be an origin
    if not origins and bad:
        origins = sorted(s for s in bad if SERVICES[s]["type"] in ("database", "external"))
    indirect = sorted(bad - set(origins))
    paths = []
    for o in origins:
        for d in sorted(dependents(g, o) & bad):
            try:
                import networkx as nx
                paths.append(" ← ".join(nx.shortest_path(g, d, o)[::-1]))
            except Exception:
                continue
    exposed = sorted(set().union(*[dependents(g, o) for o in origins]) - bad) if origins else []
    return {"probable_origins": origins, "directly_affected": origins, "indirectly_affected": indirect,
            "potentially_affected": exposed, "unaffected": sorted(set(SERVICES) - bad - set(exposed)),
            "critical_paths": paths[:8], "counts": engine.counts(health)}
