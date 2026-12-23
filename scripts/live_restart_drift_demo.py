"""Live proof run: real OpenRouter models + real Pinecone retrieval + sandbox twin, across separate OS processes.

    python -m scripts.live_restart_drift_demo            # orchestrates the three phases below, each in a NEW process

Phase 1 (process A): start the checkout-pool cascade; the War Room investigates, plans, simulates and pauses for approval.
Phase 2 (process B): a fresh interpreter reconstructs the workflow from SQLite only, proves what was persisted, then a
                     NEW payment-processor outage is injected while approval is pending and the operator approves the
                     (now stale) recommendation. Expected: refused as stale, reassessed, re-planned, re-simulated, re-paused.
Phase 3 (process C): another fresh interpreter approves the revised recommendation; execution, verification, report.

Every value written to the evidence file is read from the persisted state of that run. Nothing is hand-written.
Uses the app's normal databases (data/agent_state.sqlite, data/simulator_state.sqlite), so the incident can then be
opened in the War Room UI under "Open persisted incident".
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "week3" / "evidence"
STATE = OUT / ".live_demo_thread.json"


def _summ(s: dict) -> dict:
    return {
        "status": s.get("status"), "awaiting_approval": s.get("awaiting_approval"), "plan_version": s.get("plan_version"),
        "snapshot": {k: (s.get("snapshot") or {}).get(k) for k in ("snapshot_id", "infra_version")},
        "findings_agents": sorted((s.get("findings") or {}).keys()),
        "evidence_items": len((s.get("evidence") or {}).get("evidence", [])),
        "evidence_cutoff": (s.get("evidence") or {}).get("observation_cutoff"),
        "strategies": [{k: x.get(k) for k in ("strategy_id", "name", "action_type", "params", "eligible", "violations")}
                       for x in s.get("strategies", [])],
        "simulations": {k: {"recovered": f"{len(v.get('projected_recovered', []))}/{len(v.get('affected_at_baseline', []))}",
                            "remaining": v.get("remaining_degraded"), "newly_disrupted": v.get("newly_disrupted")}
                        for k, v in (s.get("simulations") or {}).items() if v.get("status") == "completed"},
        "recommended": (s.get("comparison") or {}).get("recommended"),
        "explanations": (s.get("comparison") or {}).get("explanations"),
        "pending_interrupt": s.get("interrupt"),
        "approval": s.get("approval"), "reassessments": s.get("reassessments"),
        "stale_plans": [{k: x[k] for k in ("plan_version", "snapshot_id", "infra_version")} for x in s.get("stale_simulations", [])],
        "tool_history": [f"{h['agent']}:{h['tool']} attempt {h['attempt']} ok={h['ok']} {h['duration_s']*1000:.0f}ms · {h['summary'][:110]}"
                         for h in s.get("tool_history", [])],
        "receipt": {k: v for k, v in (s.get("receipt") or {}).items() if k not in ("before", "after")} or None,
        "verification": {k: (s.get("verification") or {}).get(k) for k in
                         ("outcome", "recovered_services", "remaining_unhealthy", "remaining_anomalies",
                          "external_outside_control", "projection_agreement", "secondary_failures")} if s.get("verification") else None,
        "usage": s.get("usage"), "agent_seconds": s.get("agent_s"), "approval_wait_s": s.get("approval_wait_s"),
    }


def phase(n: int) -> None:
    import incident_commander.war_room as WR
    from config import get_settings
    from incident_commander.simulator import get_simulator
    cfg = get_settings()
    rec = {"phase": n, "pid": os.getpid(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "models": {"strategist/report/evidence": cfg.openrouter_model, "commander/critic": cfg.openrouter_fast_model},
           "pinecone_namespace": cfg.namespace}
    t0 = time.perf_counter()
    if n == 1:
        s = WR.start("checkout-pool", "Investigate this production incident, identify affected services, compare remediation "
                     "strategies and recommend the safest effective resolution. Request my approval before making changes.")
        STATE.write_text(json.dumps({"thread_id": s["thread_id"]}))
    else:
        tid = json.loads(STATE.read_text())["thread_id"]
        assert not WR._GRAPHS, "fresh process expected"
        s = WR.snapshot(tid)
        rec["reconstructed_from_sqlite"] = {"thread_id": tid, **{k: bool(s.get(k)) for k in
                                            ("evidence", "findings", "snapshot", "simulations", "strategies", "tool_history")},
                                            "pending_approval": s["awaiting_approval"],
                                            "receipts_so_far": len(get_simulator().receipts(s["incident_key"]))}
        if n == 2:
            before = s["snapshot"]["infra_version"]
            get_simulator().external_condition(s["incident_key"], "payflow_outage", True)
            rec["injected"] = "payflow_outage=True while approval pending (plan simulated on " + before + ")"
            rec["operator_approved"] = s["comparison"]["recommended"]
            s = WR.resume(tid, "approve", s["comparison"]["recommended"], "sre-on-call", "approve before the change was noticed")
        else:
            rec["operator_approved"] = s["comparison"]["recommended"]
            s = WR.resume(tid, "approve", s["comparison"]["recommended"], "sre-on-call", "approve revised plan")
    rec["wall_seconds"] = round(time.perf_counter() - t0, 1)
    rec["receipts_total"] = len(get_simulator().receipts(s["incident_key"]))
    rec["state"] = _summ(s)
    (OUT / f"live_phase{n}.json").write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
    print(f"phase {n} pid {os.getpid()} -> {s['status']} awaiting={s['awaiting_approval']} in {rec['wall_seconds']}s")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 1:
        phase(int(sys.argv[1]))
        return
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "LANGSMITH_TRACING": os.getenv("LANGSMITH_TRACING", "false")}
    for n in (1, 2, 3):
        r = subprocess.run([sys.executable, "-m", "scripts.live_restart_drift_demo", str(n)], cwd=ROOT, env=env)
        if r.returncode:
            sys.exit(f"phase {n} failed with exit code {r.returncode}")


if __name__ == "__main__":
    main()
