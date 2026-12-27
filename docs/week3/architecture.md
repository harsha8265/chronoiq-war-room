# ChronoIQ War Room: architecture

## Phase 1: Investigate

![Investigate](images/wr_investigate.png)

## Phase 2: Decide and act (simulate before you execute)

![Decide and act](images/wr_decide.png)

## Components

| Layer | Module | Responsibility |
|---|---|---|
| UI | `app.py`, `ui/war_room_page.py`, `ui/strategy_arena_page.py`, `ui/knowledge_page.py` (Evidence Explorer), `ui/history_page.py`, `ui/evaluation_page.py`, `ui/components.py` | One War Room product: topology, agent activity, approval center, recovery dashboard, strategy arena, evidence, history and evaluation |
| Orchestration engine | `incident_commander/war_room.py` (War Room graph), `incident_commander/workflow.py` (original single-strategy graph, kept as the internal baseline) | LangGraph `StateGraph`, conditional edges, parallel agent delegation, `interrupt()` approval, `SqliteSaver` checkpoints |
| Agents | the commander, investigator, SRE, impact, strategist, critic and recovery roles are nodes in `war_room.py`; prompts in `agents/prompts/wr_*.md` | Model calls: commander (Haiku), strategist (Sonnet), critic (Haiku), report (Sonnet), plus evidence analysis inside the investigator's tool (Sonnet). Impact, ranking and verification are deterministic |
| Tools | `incident_commander/war_room_tools.py` (+ `tools.py`) | Six typed tools returning `ToolResult` (status, duration, error category, retryability, references), all audited |
| Digital twin | `digital_twin/topology.py`, `engine.py`, `simulation.py` | Topology, rule engine, snapshots, what-if simulation, impact and blast radius |
| Strategy decisions | `strategies/ranking.py` | Eligibility validation and lexicographic ranking |
| Governance | `incident_commander/policy.py`, `simulator.py` | Allowlist and bounds, approvals bound to strategy and infrastructure version, stale-state errors, idempotency, receipts, audit trail |
| Knowledge (Week 2) | `retrieval/`, `ingestion/`, `workflows/investigation.py` | Temporal hybrid GraphRAG with the observation cutoff set to the scenario's "now" |

## Infrastructure topology and propagation

- **Edges:** A→B means **A depends on B**. A failure in B can affect A, so propagation follows edges *backwards*. Structural exposure (`dependents(B)`) is not the same as actual failure: only the engine's rules degrade services.
- **Rules** (`engine.py`), all deterministic:
  - checkout's `db.pool.max_size` sets orders-db utilisation (64 connections of demand); at ≥95% the database is saturated;
  - saturation slows payment (and grows the queue backlog), delays inventory sync, and times out checkout (31% errors);
  - the gateway passes through half of checkout's error rate;
  - a PayFlow outage fails payment unless it has failed over to the backup processor;
  - a payment failure grows the queue backlog to critical, and adds 18% errors to checkout;
  - a JWKS key mismatch gives the gateway 46% 401s;
  - services being restarted or deployed are unavailable for one simulation step.
- **Cycle:** payment ↔ order-queue. Health is recomputed until it stops changing, for at most 6 passes.

## Snapshots and simulation

- `take_snapshot` stores a frozen copy of the config, conditions and health, and identifies it by `infra_version`, a SHA-256 of the config and conditions.
- `simulate(snapshot, strategy)` deep-copies the snapshot and applies the action to the copy. It then runs a 4-step horizon (restarts and deploys take effect at step 2; config changes and failovers at step 1) and returns the projected metrics, step-by-step timeline, recovered and remaining services, newly disrupted services, blast radius, recovery steps and disruption service-steps.
- It is a pure function, so results are reproducible and order-independent (both covered by tests and the benchmark).
- The simulation tool also checks that the live state hash is unchanged.

## Governance

- **Approval records** bind the incident, thread, plan version, action, canonical parameters, `strategy_id` and `infra_version`.
- **At execution**, the tool recomputes the live `infra_version`. On a mismatch it raises `StaleStateError` and **nothing executes**. The workflow then:
  1. invalidates the approval;
  2. **reassesses** (`n_reassess`): re-inspects the infrastructure, diffs the old and new config and conditions, re-runs impact analysis, and re-validates every strategy against the new snapshot;
  3. passes a revision note to the strategist, which proposes strategies for the *current* state (plan version + 1);
  4. re-simulates and asks for a fresh approval, at most 2 times.
- **History:** stale plans and their simulations stay in state as history (`stale_simulations`).
- **Resume validation:** `resume()` checks a decision before it reaches the graph. An invalid strategy id would otherwise become the stored answer to the interrupt and wedge the thread.
- **Receipts** are idempotent by key, so a repeated request returns the original receipt without changing anything.

## Verification and terminal states

`verify_service_recovery` checks the runbook thresholds on the primary service and the status of **every internal service that was unhealthy at the snapshot**. It also flags new secondary failures, and reports external dependencies separately as outside our control.

| Outcome | Terminal status |
|---|---|
| All checks pass | `resolved` |
| Some affected services recovered, others did not | `partially_recovered` |
| Nothing recovered | `escalated` |

`rejected` means no action was executed.

## Verified diagnosis (before any strategy)

`n_verify_diagnosis` runs `verification/diagnosis.py` on the investigation answer, at the incident's knowledge cutoff, in
four steps:
1. **Material findings** come from the question and evidence only.
2. **Atomic claims** are verified against passage text by an independent model.
3. **Deterministic checks** apply: citation ids, temporal eligibility, and formal supersession from document metadata.
4. **Bounded revision:** at most one round.

The resulting `diagnosis` (status, claims, findings, coverage, corrections and version) is what the strategist plans
from. Two rules then apply:
- **Dependencies:** strategies record `depends_on_claims`. A dependency on a superseded or contradicted claim, or on
  corrected evidence, is a violation.
- **Restriction:** if the diagnosis is not verified, the recommendation is withheld (`comparison.restricted`), and a human
  may only choose a strategy explicitly.

**New evidence before execution:** `advance_knowledge` moves the cutoff forward. The execution node refuses the approved
plan (the approval records the diagnosis version), and `n_reassess` then:
1. re-runs the investigation at the new cutoff;
2. re-verifies the diagnosis;
3. lists affected claims and dependent strategies;
4. keeps the previous diagnosis in `diagnosis_history`.

The plan is then re-planned and re-simulated, and needs fresh approval.

## Model providers

`agents/providers.py` maps each agent role to an ordered route of `provider:model` targets.
- **Overrides:** set `LLM_ROUTE_<ROLE>`.
- **Bounded fallback:** at most 3 targets, tried only on errors (API failure, timeout, unparseable structured output).
- **Same schemas everywhere:** the Pydantic schemas and `json_schema` structured output are identical on every provider.
- **Telemetry:** every attempt is stored in the incident's `usage`: provider, model, attempt number, latency, tokens,
  and any error or skip reason, with a per-model breakdown.

| Role | Default route |
|---|---|
| Commander | `openrouter:anthropic/claude-haiku-5.5` |
| Strategist, report | `openrouter:anthropic/claude-sonnet-5.5` → `openrouter:anthropic/claude-haiku-5.5` |
| Risk & critic (independent) | [`nebius:$NEBIUS_CRITIC_MODEL` →] `openrouter:google/gemini-4-hydrogen` |

**Nebius Token Factory** uses an OpenAI-compatible endpoint, `https://api.tokenfactory.nebius.com/v1/`.
- It is optional and never needed at startup.
- A route entry naming Nebius is **skipped, and recorded as skipped**, unless `NEBIUS_API_KEY` is set.
- No Nebius result is ever simulated.

## Memory and retention

| Memory | Store | Retention |
|---|---|---|
| Knowledge | Pinecone namespace `chronoiq-week3` | Re-ingested on demand |
| Workflow (findings, strategies, simulations, approvals, report) | `data/agent_state.sqlite` (LangGraph checkpoints) | Until the user deletes the file |
| Operational state, approvals, receipts, audit | `data/simulator_state.sqlite` | Until reset or deleted |
| Simulation | Snapshots and results inside the workflow checkpoint | As workflow memory |
