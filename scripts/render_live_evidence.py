"""Render docs/week3/live_evidence.md from the JSON written by scripts/live_restart_drift_demo.py (no hand-typed values)."""
import json
from pathlib import Path

E = Path(__file__).resolve().parents[1] / "docs" / "week3" / "evidence"
P = [json.loads((E / f"live_phase{n}.json").read_text(encoding="utf-8")) for n in (1, 2, 3)]


def strategies(s):
    rows = ["| Strategy | Action | Params | Eligible | Simulated recovery | Ranking explanation (from simulation) |", "|---|---|---|---|---|---|"]
    for x in s["strategies"]:
        sim = s["simulations"].get(x["strategy_id"], {})
        rows.append(f"| {x['strategy_id']} {x['name']} | `{x['action_type']}` | `{json.dumps(x['params'])}` | {x['eligible']} | "
                    f"{sim.get('recovered', '–')} | {(s['explanations'] or {}).get(x['strategy_id'], '–')} |")
    return "\n".join(rows)


def tools(s, start=0):
    return "\n".join(f"{i + 1}. `{t}`" for i, t in enumerate(s["tool_history"]) if i >= start)


p1, p2, p3 = P
s1, s2, s3 = p1["state"], p2["state"], p3["state"]
ra = s2["reassessments"][-1]
md = f"""# Live end-to-end evidence: restart, changing environment, partial recovery

**What this is.** One live War Room incident (`{p2['reconstructed_from_sqlite']['thread_id']}`) run by
`python -m scripts.live_restart_drift_demo`, which runs each phase in a **separate operating-system process**, so the
workflow must be rebuilt from SQLite every time (this is not a Streamlit rerun).
- **Live calls:** real OpenRouter inference and real Pinecone retrieval (namespace `{p1['pinecone_namespace']}`).
- **Models:** {', '.join(f'{k}: `{v}`' for k, v in p1['models'].items())}.
- **Infrastructure:** the local simulated digital twin. No real infrastructure exists.
- **Source of every value below:** `docs/week3/evidence/live_phase{{1,2,3}}.json`, written by that run and rendered by
  `scripts/render_live_evidence.py`.

**Disclosure.** The first attempt at this run crashed *after* phase 1, in my own summary code (a wrong field name,
`duration_ms` instead of `duration_s`). That attempt left one paused incident in the local database. I fixed the script and
re-ran all three phases from the start; the run below is the complete second attempt.

## Phase 1: investigate, simulate, pause (process {p1['pid']}, {p1['wall_seconds']} s wall time)
- **Status:** `{s1['status']}`, plan v{s1['plan_version']}, snapshot `{s1['snapshot']['snapshot_id']}` at infrastructure version `{s1['snapshot']['infra_version']}`.
- **Agents that reported:** {', '.join(s1['findings_agents'])}.
- **Evidence:** {s1['evidence_items']} items, observation cutoff {s1['evidence_cutoff']}.
- **Model usage:** {s1['usage']['model_calls']} calls, {s1['usage']['input_tokens']} input / {s1['usage']['output_tokens']} output tokens. Agent time {s1['agent_seconds']:.1f} s.

{strategies(s1)}

**Recommended:** {s1['recommended']}. **Receipts written:** {p1['receipts_total']} (nothing executed before approval).

**Tool calls:**
{tools(s1)}

## Phase 2: restart, new failure during approval, stale refusal, reassessment (process {p2['pid']}, {p2['wall_seconds']} s)
**Rebuilt from SQLite in a fresh process:**
`{json.dumps(p2['reconstructed_from_sqlite'])}`

**Then:** {p2['injected']}. The operator approved the old recommendation, **{p2['operator_approved']}**.

**Outcome:**
- **Execution refused:** the `execute_approved_remediation` call failed with `stale_state`, so nothing changed (receipts: {p2['receipts_total']}).
- **Approval marked stale:** `{json.dumps({k: v for k, v in s2['approval']['previous'].items() if k in ('approval_id', 'strategy_id', 'infra_version')})}`.
- **Reassessment:**
  - version `{ra['from_infra_version']}` → `{ra['to_infra_version']}`
  - changes: {ra['changes']}
  - newly unhealthy: {ra['newly_unhealthy']}
  - probable origins now: {ra['probable_origins']}
- **Previous plan kept as stale history:** `{json.dumps(s2['stale_plans'])}`.
- **Revised strategies:** plan v{s2['plan_version']}, freshly simulated on snapshot `{s2['snapshot']['snapshot_id']}`, then paused for a **fresh approval**:

{strategies(s2)}

**Tool calls in this phase** (after the {len(s1['tool_history'])} from phase 1):
{tools(s2, len(s1['tool_history']))}

## Phase 3: fresh approval, execution, independent verification (process {p3['pid']}, {p3['wall_seconds']} s)
- **Approved:** {p3['operator_approved']} (plan v{s3['plan_version']}, infrastructure `{s3['approval']['infra_version']}`).
- **Receipt:** `{json.dumps(s3['receipt'])}`.
- **Verification:**
  - outcome **{s3['verification']['outcome']}**
  - recovered {s3['verification']['recovered_services']}
  - still unhealthy {s3['verification']['remaining_unhealthy']}
  - outside our control {s3['verification']['external_outside_control']}
  - projection matched sandbox: {s3['verification']['projection_agreement']}
- **Unresolved problems identified by the recovery agent:**
{chr(10).join('  - ' + a for a in s3['verification']['remaining_anomalies'])}
- **Terminal status:** `{s3['status']}` (not reported as resolved).
- **Totals:** {s3['usage']['model_calls']} model calls; agent time {s3['agent_seconds']:.1f} s (excludes approval wait {s3['approval_wait_s']:.1f} s).

## What this does and does not show
- **Shown:** the workflow survives a real process restart; a change in the environment invalidates a granted
  approval at the execution boundary; the agent reassesses and revises its strategies instead of executing the outdated plan;
  verification reports partial recovery honestly.
- **Not shown:**
  - Agreement between projection and sandbox is expected, because both use the same rule engine. It checks
    workflow consistency, not how a real system would behave.
  - In the twin, failing over payments alone recovers nothing while the database is still saturated. With two
    faults active, no single allowlisted action recovers everything; a second remediation would need its own
    approval cycle.
"""
(E.parent / "live_evidence.md").write_text(md, encoding="utf-8")
print("ok")
