"""Deterministic strategy eligibility and ranking (no model involvement).

Ranking is lexicographic over configurable criteria, applied only to eligible strategies whose
simulation completed:
  1. restores all critical services            (True first)
  2. fewest remaining unhealthy services
  3. least modelled disruption (service-steps worse than baseline)
  4. fastest simulated recovery (steps; never-recovers sorts last)
  5. smallest potential blast radius
Scores are not probabilities; they are an ordered tuple shown to the human.
"""
from __future__ import annotations

import os
from typing import Any

from digital_twin.simulation import SimulationResult, Snapshot, Strategy
from digital_twin.topology import SERVICES
from incident_commander import policy

DEFAULT_CRITERIA = ["critical_restored", "remaining_unhealthy", "disruption", "recovery_steps", "blast_radius"]


def criteria() -> list[str]:
    raw = os.getenv("WAR_ROOM_RANKING", ",".join(DEFAULT_CRITERIA))
    crit = [c.strip() for c in raw.split(",") if c.strip()]
    unknown = set(crit) - set(DEFAULT_CRITERIA)
    if unknown:
        raise ValueError(f"unknown ranking criteria {unknown}")
    return crit


def validate_strategy(st: Strategy, runbooks: list[dict], deployments: list[dict], snap: Snapshot) -> list[str]:
    """Hard constraints. Returns violations (empty = eligible)."""
    rb = next((r for r in runbooks if r["runbook_id"] == st.runbook_id), None)
    problems = policy.validate_action(st.action_type, st.params, rb)
    if st.params.get("service") not in SERVICES:
        problems.append(f"unknown target service {st.params.get('service')}")
    if st.action_type == "restore_config" and not problems:
        prev = [d["diff"][st.params["property"]]["from"] for d in deployments if st.params["property"] in d.get("diff", {})]
        if not prev:
            problems.append("no deployment record shows the previous known-good value")
        elif st.params["value"] != prev[-1]:
            problems.append(f"value {st.params['value']} differs from recorded known-good value {prev[-1]}")
    if st.action_type == "rollback_deployment" and not problems:
        svc_deps = [d for d in deployments if d["service"] == st.params["service"] and d["kind"] == "code"]
        if not svc_deps or svc_deps[-1]["previous_version"] != st.params["target_version"]:
            problems.append("rollback target is not the previous version in deployment history")
    if st.action_type == "failover_payment_processor" and not problems:
        if snap.health["payflow-gateway"]["status"] == "healthy":
            problems.append("precondition failed: the primary payment processor is healthy")
    return problems


def sort_key(sim: SimulationResult, crit: list[str]) -> tuple:
    vals = {"critical_restored": 0 if sim.critical_restored else 1,
            "remaining_unhealthy": len([s for s in sim.remaining_degraded if SERVICES[s]["type"] != "external"]),
            "disruption": sim.disruption_service_steps,
            "recovery_steps": sim.recovery_steps if sim.recovery_steps is not None else 99,
            "blast_radius": len(sim.blast_radius)}
    return tuple(vals[c] for c in crit)


def rank(strategies: list[dict], sims: dict[str, dict]) -> dict[str, Any]:
    """strategies: dicts with eligibility; sims: strategy_id -> SimulationResult dict."""
    crit = criteria()
    rows = []
    for st in strategies:
        sim = sims.get(st["strategy_id"])
        if not st["eligible"]:
            rows.append({"strategy_id": st["strategy_id"], "rank": None, "status": "rejected",
                         "reason": "; ".join(st["violations"])})
            continue
        if not sim or sim["status"] != "completed":
            rows.append({"strategy_id": st["strategy_id"], "rank": None, "status": "simulation_failed",
                         "reason": (sim or {}).get("error") or "not simulated"})
            continue
        res = SimulationResult(**sim)
        rows.append({"strategy_id": st["strategy_id"], "status": "eligible", "key": list(sort_key(res, crit)),
                     "reason": ""})
    eligible = sorted([r for r in rows if r["status"] == "eligible"], key=lambda r: (r["key"], r["strategy_id"]))
    for i, r in enumerate(eligible, start=1):
        r["rank"] = i
    recommended = eligible[0]["strategy_id"] if eligible else None
    # a recommendation must actually improve things: it must recover at least one affected internal service
    if recommended:
        best = SimulationResult(**sims[recommended])
        if not best.projected_recovered:
            recommended = None
    return {"criteria": crit, "rows": rows, "recommended": recommended,
            "tradeoffs": _tradeoffs(eligible, sims, crit), "explanations": explain(rows, sims),
            "no_effective_reason": None if recommended or not eligible else
            "no eligible strategy recovers any affected internal service in simulation"}


def explain(rows: list[dict], sims: dict[str, dict]) -> dict[str, str]:
    """One sentence per strategy, built only from the deterministic simulation output (never from a model)."""
    out = {}
    for r in rows:
        sid = r["strategy_id"]
        if r["status"] != "eligible":
            out[sid] = f"Not ranked ({r['status']}): {r['reason']}"
            continue
        m = sims[sid]
        internal_left = [x for x in m["remaining_degraded"] if SERVICES[x]["type"] != "external"]
        parts = [f"Rank {r['rank']}: recovers {len(m['projected_recovered'])}/{len(m['affected_at_baseline'])} affected services"
                 + (f" by step {m['recovery_steps']}" if m["recovery_steps"] else ""),
                 f"{len(internal_left)} internal service(s) still unhealthy" + (f" ({', '.join(internal_left)})" if internal_left else ""),
                 f"{m['disruption_service_steps']} service-step(s) of self-inflicted disruption",
                 f"blast radius {len(m['blast_radius'])}"]
        if m["newly_disrupted"]:
            parts.append(f"causes secondary disruption of {', '.join(m['newly_disrupted'])}")
        if not m["critical_restored"]:
            parts.append("does not restore every critical service")
        out[sid] = "; ".join(parts) + "."
    return out


def _tradeoffs(eligible: list[dict], sims: dict[str, dict], crit: list[str]) -> list[str]:
    if len(eligible) < 2:
        return []
    a, b = eligible[0], eligible[1]
    notes = []
    for i, c in enumerate(crit):
        if a["key"][i] != b["key"][i]:
            notes.append(f"{a['strategy_id']} beats {b['strategy_id']} on {c.replace('_', ' ')} "
                         f"({a['key'][i]} vs {b['key'][i]})")
            break
    sa, sb = sims[a["strategy_id"]], sims[b["strategy_id"]]
    if len(sa["blast_radius"]) > len(sb["blast_radius"]):
        notes.append(f"{a['strategy_id']} has a larger potential blast radius ({len(sa['blast_radius'])} vs "
                     f"{len(sb['blast_radius'])} services)")
    return notes
