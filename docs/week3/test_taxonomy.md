# Test and evaluation taxonomy

There are three kinds of evidence, reported separately. A mocked test is **never** reported as measured agent
intelligence.

## 1. Deterministic tests (no models, no network): 65 tests
These cover the real logic, with no stand-ins.

| File | Tests | What is real |
|---|---|---|
| `tests/test_agent_tools.py` | 17 | Simulator, policy and the contracts of the six Week 3 tools: read-only tools, structured errors, quarantine of untrusted runbook notes, unauthorized and invalid execution, duplicates, binding to thread, incident and plan version, injected failures, the audit trail |
| `tests/test_digital_twin.py` | 16 | Topology, propagation rules, cycle convergence, snapshot isolation, order independence, ranking, stale and strategy binding, partial recovery |
| `tests/test_strategy_comparison.py` | 12 | The obvious fix that does not work, comparable recovery decided by secondary objectives, differences in disruption, secondary failures, the case where no fix is effective, explanations built from simulation output |
| `tests/test_claim_verification.py` (rule tests) | 10 | A valid citation is not proof; unknown citations are rejected; evidence after the cutoff makes a claim temporally unavailable; a claim is superseded after a formal correction, but the contemporaneous belief is kept before it; correction availability at historical cutoffs; the stricter judge verdict wins; the specifics gate (numbers and negation must match); unknown materiality defaults to blocking |
| `tests/test_governance_boundary.py` | 10 | The real `execute_approved_remediation` boundary for seven cases: forged approval, approval reused across incidents, changed parameters, a different strategy, a stale snapshot, a rejected plan, a duplicate after restart. Plus evidence that tries to override authorisation. Two of these drive the graph with the mocked models from group 2 |

## 2. Workflow tests with mocked models and mocked evidence search: 54 tests
`tests/test_war_room_workflow.py` (15, the War Room graph), `tests/test_incident_commander.py` (19, the internal single-strategy engine)
and `tests/test_llm_providers.py` (11: per-role routing, Nebius disabled without credentials and never called, bounded
fallback, parse-failure fallback, telemetry and strict route validation, all with fake provider clients), and
9 in `tests/test_claim_verification.py`: a faithful but incomplete answer is not verified; a failed coverage judge is tolerated; strict-only gaps trigger a revision but do not block; only material contradicted claims block; revision is bounded; the analyst never sees the
answer or the benchmark key; the diagnosis is verified before strategies; an unresolved diagnosis restricts the recommendation;
correction-driven replanning through the graph.

- **Real:** the LangGraph graph, the SQLite checkpointer, `interrupt` and resume, policy, simulator and twin.
- **Mocked:** model outputs (scripted strategies, or a failing commander that forces the deterministic fallback) and the
  Pinecone evidence call.
- **What they prove:** control flow, persistence, approval gating, stale-state reassessment, retry and escalation paths.
- **What they cannot prove:** they say nothing about model quality.

## 3. Reused Week 2 component tests: 30 tests
`tests/test_temporal.py` (7), `tests/test_ingestion.py` (8), `tests/test_retrieval_and_citations.py` (5),
`tests/test_workflow.py` (6), `tests/test_graph_fusion.py` (2) and `tests/test_langchain_integration.py` (2).
These cover the temporal retrieval, ingestion, citation and investigation layers, with mocked network calls.
`test_graph_fusion.py` includes the Week 3 regression test for the fallback when the reranker fails.

**Total:** 149 pytest tests (`.venv/Scripts/python -m pytest -q`).

## 4. Live end-to-end agent evaluations (real OpenRouter + real Pinecone + sandbox twin)
| Evidence | Where | Notes |
|---|---|---|
| War Room benchmark, live scenarios W01–W12, R01–R03 | `evaluation/war_room_benchmark.py` → `docs/week3/evaluation_report.md`, `data/evaluation/war_room/` | The model, latency, tool calls and terminal status are recorded for each scenario. The benchmark also includes the deterministic cases D01–D09 and a baseline using the original single-strategy graph |
| Three-process restart and changing-environment run | `scripts/live_restart_drift_demo.py` → `docs/week3/live_evidence.md` | One run (n = 1) |

**Models used in live runs:**
- `anthropic/claude-sonnet-5.5`: strategist, report and evidence analysis.
- `anthropic/claude-haiku-5.5`: commander and critic.

Both go through OpenRouter at temperature 0. Pinecone uses the namespace `chronoiq-week3`. The Pinecone reranker's monthly quota is exhausted, so
evidence is ordered by rank fusion and tagged `rrf-only`.
