# Architecture: ChronoIQ Agentic Incident Commander

![Agent architecture](images/agent_architecture.png)

## Components

| Layer | Module | Responsibility |
|---|---|---|
| UI | `app.py`, `ui/*_page.py` | Streamlit multipage app: Incident Commander, Knowledge Investigation (Week 2), Incident History, Agent Evaluation |
| Orchestration | `incident_commander/workflow.py` | LangGraph `StateGraph` with typed `IncidentState`; conditional edges; `interrupt()` approval; `SqliteSaver` checkpoints |
| Tools | `incident_commander/tools.py` | Six typed tools (Pydantic schemas, `StructuredTool` registry) returning `ToolResult`; every call audited |
| Policy | `incident_commander/policy.py` | Action allowlist, runbook parameter bounds, approval creation and verification, idempotency keys |
| Simulator | `incident_commander/simulator.py` | SQLite-backed operational state, deterministic recovery rules, failure injection, approvals, receipts, audit, run history |
| Knowledge (reused) | `retrieval/`, `workflows/investigation.py`, `ingestion/` | Week 2 temporal hybrid GraphRAG, called by `search_incident_evidence` |
| Prompts | `agents/prompts/ic_*.md` (+ Week 2 prompts) | Commander, planner and report instructions |
| Evaluation | `evaluation/agent_benchmark.py` | 17 scenarios with expected outcomes defined separately from the agent |

## Control flow

| Node | Type | What it does |
|---|---|---|
| `observe` | deterministic | Initialises state and the audit trail |
| `commander` | model + guards | Haiku chooses `call_tool`, `propose_remediation` or `escalate`. Guards: tool budget, read-only tool set, Pydantic argument validation, preconditions (evidence and runbook before planning; never force a failed tool), and a deterministic fallback policy |
| `run_tool` | deterministic | Executes the chosen read-only tool; retries transient failures (≤2, exponential backoff); records permanent failures |
| `plan` | model + policy | Sonnet proposes a runbook-backed action. Policy validates the allowlist and bounds, and checks that `restore_config` values equal the recorded known-good value. Invalid plans get a bounded re-plan (3 rounds), then escalation |
| `approval` | human | `interrupt(payload)`. On resume: `approve` → `policy.grant_approval` (bound to incident, thread, plan version, action and canonical params); `reject` → terminal; `revise` → invalidate, increment the plan version, re-plan |
| `execute` | deterministic | Takes fresh pre-metrics, then `execute_approved_remediation`, which re-checks approval, bounds and idempotency inside the tool |
| `verify` | deterministic | `verify_service_recovery` against runbook thresholds using the mutated simulator state |
| `escalate`, `report` | deterministic + model | Terminal status set in code; Sonnet writes only the narrative (with a deterministic fallback); receipts and verification are copied from state, never generated |

## Time discipline (reused from Week 2)

Each scenario has a simulated "now" (for example 10:40 for the checkout outage). `search_incident_evidence` passes it as the Week 2 observation cutoff, so the agent can never read the next-day postmortem while it is "live" in the incident. The live evidence check returned 10 items, none observed after 10:40.

## Persistence and memory

| Store | File | Contents | Retention |
|---|---|---|---|
| Workflow memory | `data/agent_state.sqlite` | LangGraph checkpoints per thread: evidence, decisions, tool history, plans, approvals, receipts, verification, report | Until the user deletes the file |
| Operational state | `data/simulator_state.sqlite` | Simulator state per incident, approvals, receipts, audit trail, run history | Until the user resets or deletes |
| Knowledge memory | Pinecone namespace `chronoiq-week3` | Synthetic incident corpus (59 chunks) | Re-ingested on demand |

The Week 2 graphs are compiled with `checkpointer=False`. When they run inside a Week 3 tool they would otherwise inherit the parent's SQLite checkpointer, which was a live-run bug (see the implementation log).
