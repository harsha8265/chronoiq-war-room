# ChronoIQ War Room: upgrade plan (from the actual Incident Commander code)

Baseline: branch `main` @ `6d0b1bb`, clean tree, 66 tests passing. Week 2 (`harsha8265/chronoiq` @ `e9aad95`) is unchanged (md5 fingerprint check).

## What exists (inspected)
- `incident_commander/workflow.py`: LangGraph `StateGraph` (observe → commander loop → plan → interrupt approval → execute → verify → escalate/report), `SqliteSaver` checkpoints, deterministic guards and fallback, revision versioning.
- `incident_commander/tools.py`: six tools (health, evidence, deployments, runbooks, execute, verify). Evidence search reuses the Week 2 temporal GraphRAG with the scenario's "now" as the cutoff.
- `incident_commander/policy.py`: allowlist, runbook bounds, approvals bound to incident, thread, plan version, action and canonical params; idempotency keys.
- `incident_commander/simulator.py`: SQLite state per incident, but **one service per scenario with a hand-written recovery rule**: no topology, no propagation, no snapshots, no what-if.
- UI: four Streamlit pages branded "Incident Commander". Evaluation: a 17-scenario benchmark.
- Known constraint: the Pinecone reranker monthly quota is exhausted; evidence search uses the rank-fusion fallback.

## Reuse unchanged
Week 2 retrieval and knowledge graph, `policy` primitives, checkpointing, the audit/receipt store, the evidence tool, and the original workflow (kept as the **internal baseline** for ablation and regression tests).

## Enhance
- Simulator → state shape kept (`config`, `health` per service) but health is now computed by the digital-twin engine for **all services**.
- Approvals → add `strategy_id` and `infra_version` bindings, checked at the execution boundary.
- Verification → multi-service, with a partial-recovery outcome.
- UI → one "ChronoIQ War Room" identity.

## New
- `digital_twin/`: Pydantic models, a NetworkX topology (edge A→B = "A depends on B"; failures propagate against edge direction), a deterministic rule engine with bounded fixed-point iteration (cycle safe), immutable hashed snapshots, isolated what-if simulation over a bounded horizon, and impact / blast-radius analysis.
- `strategies/`: deterministic validation and ranking of candidate strategies.
- `incident_commander/war_room.py`: the multi-agent War Room graph. The commander delegates to Investigator / SRE / Impact agents **in parallel**; findings are consolidated with conflict detection; the strategy planner produces 2–4 candidates; isolated simulations are compared and ranked; a risk critic explains; the human selects and approves; the active state version is checked before execution; then execute, multi-service verification, and resolved / partially recovered / escalated.
- Agent-facing tools consolidated to six: `search_incident_evidence`, `inspect_infrastructure`, `retrieve_operational_runbook`, `simulate_remediation_strategy`, `execute_approved_remediation`, `verify_service_recovery`.

## Risks
- Changing simulator metrics could break the existing tests and benchmark expectations, so the engine reproduces the existing checkout and login numbers.
- Approval schema migration: add columns with `ALTER TABLE`, defaulting for old rows.
- Simulation and execution share transition rules, so their agreement does not validate real-world accuracy (to be disclosed).

## Handout gaps to cover
Multi-agent coordination, the what-if innovation, partial recovery, and updated docs, demo and evaluation under the single War Room identity.
