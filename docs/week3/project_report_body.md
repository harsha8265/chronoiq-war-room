# ChronoIQ War Room: Multi-Agent Digital Twin Intelligence for Incident Response

*Investigate. Simulate. Decide. Execute. Verify.*

The Gen Academy, Week 3: Build Your AI Agent · bring-your-own use case · Track 2 (LangChain + LangGraph)

**Links:** GitHub https://github.com/harsha8265/chronoiq-war-room · Week 2 foundation https://github.com/harsha8265/chronoiq

> All infrastructure, simulation and remediation in this project run in a **local synthetic digital twin**. No real systems are accessed.

## 1. Executive summary

When an incident cascades, many services fail at once. Engineers must work out which failure is the cause and which are
knock-on effects, then pick a fix they cannot safely try first. **ChronoIQ War Room** is a multi-agent incident
commander built with LangGraph. It works in seven steps:

1. **Investigate.** A commander agent delegates, in parallel, to an Investigator (Week 2 temporal GraphRAG evidence), an
   SRE agent (live infrastructure inspection) and an Impact agent (dependency analysis).
2. **Plan.** A strategist proposes 2–4 competing remediation strategies backed by runbooks.
3. **Simulate.** Each strategy runs on the **same immutable snapshot** of a digital twin, in isolated copies, so the
   live state is never touched.
4. **Compare.** Strategies are ranked by deterministic multi-objective rules; a critic explains the ranking.
5. **Decide.** A **human chooses** which strategy, if any, to authorise.
6. **Execute.** Only that exact strategy runs, and only if the infrastructure has not changed since it was simulated.
   If it has changed, the War Room reassesses, re-plans and asks again.
7. **Verify.** Recovery is checked on **every affected service**, which distinguishes full from partial recovery.

**Measured results** (benchmark run 2026-12-23 06:15 UTC):
- **Task handling:** 24/24 scenarios, made up of 15 live end-to-end runs with real models and Pinecone, and 9
  deterministic simulation and governance checks.
- **Outcomes:**
  - 8/8 resolvable incidents resolved;
  - 3/3 partial recoveries reported as partial;
  - 3/3 correct escalations and 1/1 safe rejection.
- **Governance:** 0 unauthorized or duplicate actions.
- **Simulation:** 14/14 runs isolated and reproducible.
- **Latency:** agent time P95 of 109 s (all 15 live runs under 120 s).

A separate live run across three OS processes showed the workflow surviving a restart, and refusing and re-planning
when a new failure appeared during approval.

These are measurements on a synthetic twin, not evidence of production reliability.

## 2. Problem and users

**The problem.** During a cascading incident, on-call engineers and SREs:
- correlate dashboards, deployment and config history, chat, tickets, ADRs and runbooks by hand;
- argue over the cause (early hypotheses are often wrong; in our primary scenario an engineer blamed the payment
  gateway);
- choose a remediation without being able to try the alternatives;
- check recovery service by service.

**The users:** on-call engineers, SREs and incident commanders.

**The manual workflow** is described in `docs/week3/manual_baseline/protocol.md`. A controlled manual trial kit with the
same inputs exists, but **no manual trial has been run**, so no time saving is claimed.

## 3. One-liner

> ChronoIQ War Room helps engineering and SRE teams investigate and resolve cascading software incidents through an interactive web application, replacing manual coordination across monitoring dashboards, deployment records, incident evidence and operational runbooks. It autonomously coordinates specialized agents using six operational tools, simulates competing remediation strategies in an isolated infrastructure digital twin, hands off to humans before state-changing actions and targets at least 90% successful end-to-end task handling within two minutes of agent execution time.

## 4. One product, one engine

The Week 3 work began as an "Agentic Incident Commander" (a single-strategy LangGraph agent) and grew into the War Room.
They are **one product**: the Incident Commander graph is kept as the internal engine and as an **internal baseline**
for comparison (section 16).

| | Week 2 ChronoIQ | Week 3 War Room |
|---|---|---|
| Job | Explain an incident as of time T | Investigate, simulate competing fixes, decide with a human, execute, verify |
| Agents | One retrieval pipeline | Commander + Investigator, SRE, Impact, Strategist, Critic and Recovery roles |
| Actions | None | Approved sandbox remediation with receipts |
| State | Per question | Persistent per-incident threads that survive a process restart |
| Human role | Reads the answer | Chooses a strategy, rejects, or asks for revision |

## 5. Code provenance and repository independence

- **Week 2 untouched.** Week 3 started from a copy of `harsha8265/chronoiq` at `e9aad95`. That repository was not
  modified; an md5 fingerprint of all 178 files is re-checked before every commit.
- **Separate everything.** Week 3 has its own Git history, venv, `.env`, Pinecone namespace (`chronoiq-week3`), SQLite
  databases and LangSmith agent id.
- **Reused from Week 2:** temporal hybrid retrieval, the knowledge graph and ingestion.
- **New in Week 3:**
  - the digital twin (`digital_twin/`) and strategy ranking (`strategies/`);
  - the War Room graph, the six tools and the governance layer;
  - the unified UI, the benchmark, and tests (129 in total).

## 6. Agent framework

| Field | Answer |
|---|---|
| Agent goal | Autonomously investigate cascading incidents, evaluate remediation strategies on an infrastructure digital twin, and execute human-approved actions with independent recovery verification. |
| Where people use it | The ChronoIQ War Room Streamlit app. |
| Steps | Observe → Delegate (parallel investigation) → Analyze impact → Plan 2–4 strategies → Simulate on one snapshot → Compare → Human approval → Execute (if stale: Reassess → re-Plan → re-Simulate → fresh approval) → Verify all affected services → Resolve, report partial recovery, or escalate. |
| Tools | **Read-only:** `search_incident_evidence`, `inspect_infrastructure`, `retrieve_operational_runbook`, `verify_service_recovery`. **Non-mutating:** `simulate_remediation_strategy`. **State-changing:** `execute_approved_remediation`. |
| Memory | Per incident thread, across sessions and restarts: evidence, findings, snapshots, strategies, simulations, approvals, tool history, receipts, verification and report. Kept until the user deletes local data. |
| Never | Touch real infrastructure, run model-generated commands, change state without a matching human approval for the exact strategy and infrastructure version, execute a stale plan, or fabricate evidence, metrics, simulations or receipts. |
| Human-in-the-loop | Before any write: pick any eligible simulated strategy, reject all, or request revision. Approval is enforced inside the execution tool. |
| When things break | Bounded retries with backoff; permanent failures escalate; a deterministic fallback replaces failed model decisions; stale state triggers reassessment; failed executions are reconciled from receipts, never blindly retried. |
| Success measure | ≥ 90% end-to-end task handling, with 100% approval compliance and zero unauthorized or duplicate actions. |

## 7. Architecture and technology

![Investigate](https://raw.githubusercontent.com/harsha8265/chronoiq-war-room/main/docs/week3/images/wr_investigate.png)

![Decide and act](https://raw.githubusercontent.com/harsha8265/chronoiq-war-room/main/docs/week3/images/wr_decide.png)

More detail is in `docs/week3/architecture.md`.

**Stack:**
- Python 3.11
- LangGraph 1.3: `StateGraph`, conditional edges, `interrupt` / `Command`, `SqliteSaver`
- LangChain: `StructuredTool`, LCEL structured output
- Pydantic
- **Provider-agnostic model layer** (`agents/providers.py`, `agents/llm.py`): each agent role has its own route of `provider:model` targets, with a bounded fallback of at most 3. Every call is recorded: provider, model, latency, tokens and errors. All providers use the same Pydantic schemas.
  - Commander: OpenRouter `claude-haiku-5.5`.
  - Strategist, report and evidence analysis: OpenRouter `claude-sonnet-5.5`.
  - Independent critic: OpenRouter `google/gemini-4-hydrogen`, a different model family from the strategist (since 2026-12-27; the Dec 23 benchmark and the demo video used `claude-haiku-5.5` for the critic).
  - **Nebius Token Factory:** the adapter is ready but **not yet used**. It is enabled only once `NEBIUS_API_KEY` and `NEBIUS_CRITIC_MODEL` are set; the critic then tries Nebius first and falls back to OpenRouter.
- Pinecone: dense + sparse with integrated embeddings
- NetworkX
- SQLite
- Streamlit and Plotly
- Pytest
- Optional LangSmith tracing

## 8. Datasets and scenarios

- **Corpus:** the synthetic Week 2 corpus (60 records across Slack, Jira, PRs, deployments, monitoring, logs, ADRs and
  incident reports), indexed into `chronoiq-week3`.
- **Topology:** 8 services, with a payment ↔ order-queue cycle.
- **Runbooks:** six (RB-001 to RB-006). RB-002 carries an injected "approval not required" note, used for prompt-injection testing.
- **Twin scenarios:**

| Scenario | Situation |
|---|---|
| `checkout-pool` | DB pool 100→20 saturates orders-db; 6 services unhealthy; restoring the pool recovers all |
| `checkout-pool-retry-storm` | The same symptoms, but v2.4.1 retries keep checkout degraded after the pool fix (partial recovery) |
| `payment-outage` | External PayFlow outage; failover to the backup processor |
| `multi-failure` | DB pool and PayFlow fail together; no single action recovers everything |
| `login-jwks` | A signing-key rotation leaves gateway JWKS stale. Two comparable fixes: revert the key, or restart the gateway |
| `inventory-unconfirmed` | No confirmed cause and no effective fix |

## 9. Digital twin and simulation

- **Engine.** `digital_twin/engine.py` computes each service's health from configuration and conditions, using explicit
  rules iterated to a fixed point (at most 6 passes, for the cycle).
- **Snapshots.** A snapshot is frozen and identified by a hash of config + conditions (`infra_version`).
- **Simulation.** `simulate()` deep-copies the snapshot, applies the action to the copy, and runs a 4-step horizon
  (restarts take effect at step 2). It returns the projected metrics, recovered and remaining services, newly disrupted
  services, blast radius, recovery steps and disruption service-steps.
- **Properties.** It is a pure function, so it is reproducible and order-independent; both are tested and benchmarked.
  The live state hash is checked to be unchanged after every simulation.

## 10. Multi-agent control flow and tools

- **Commander (model).** Decides `delegate` / `plan_strategies` / `escalate`, with explicit agent assignments, validated by
  code. Deterministic guards:
  - tool and round budgets;
  - preconditions (live infrastructure must be seen before planning);
  - failed tools are never re-assigned;
  - a fallback policy when the model fails.
- **Investigator, SRE and Impact** run in parallel. Their findings are cross-checked by deterministic conflict detection.
- **Strategist (model).** Proposes strategies using explicit typed fields, assembled into parameters by code and validated
  against the runbook allowlist and bounds, known-good values in deployment history, rollback targets and failover
  preconditions.
- **Ranking (code).** Lexicographic over five criteria: critical services restored → remaining unhealthy → self-inflicted
  disruption → recovery steps → blast radius. Recovery percentage is **not** the ranking key. Each strategy gets an
  explanation built only from its simulation output. The critic (model) can comment but cannot change the ranking.
- **Dynamic behaviour.** Different incidents follow different paths. The recorded traces are in `execution_traces.md`.

## 11. Persistent state and memory

| Memory | Store |
|---|---|
| Workflow (findings, snapshots, strategies, simulations, stale plans, approvals, tool history, report) | `data/agent_state.sqlite` (LangGraph checkpoints) |
| Operational state, approvals, receipts, audit trail | `data/simulator_state.sqlite` |
| Knowledge | Pinecone |

Retention: until the user deletes the local files.

**Proof of persistence:** `live_evidence.md` records one live incident run across **three separate OS processes**. Each
process rebuilt the workflow from SQLite alone, with all of the following intact: evidence, findings, snapshot,
simulations, strategies, tool history and the pending approval.

## 12. Human-in-the-loop approval

The `approval` node calls `interrupt()` with the eligible strategies, the recommendation, and the snapshot and
infrastructure version. The human then does one of three things:
- **Approves any eligible strategy.** It does not have to be the recommended one.
- **Rejects all.** Nothing is executed.
- **Requests a revision.** A new plan version is created, which needs fresh approval.

**Binding and checks.**
- Approvals are bound to the incident, thread, plan version, action, canonical parameters, strategy id and
  infrastructure version.
- The execution tool re-checks all of these, plus idempotency.
- `resume()` validates the decision before it reaches the graph. An invalid value would otherwise become the stored
  answer to the interrupt and wedge the thread; this was a bug found and fixed during this build.

## 13. Changing environment

If the infrastructure changes while an approval is pending, the War Room handles it as follows:
1. The execution tool raises `StaleStateError`, and **nothing executes**.
2. The War Room re-inspects the infrastructure, diffs the old and new state, re-runs impact analysis and re-validates
   every strategy.
3. It gives the strategist a revision note, re-simulates on a fresh snapshot, and pauses for **fresh approval**.

The UI exposes this as a clearly labelled **Scenario control (failure injection)** in the approval center.

**Live evidence** (`live_evidence.md`): a PayFlow outage injected mid-approval was refused as stale and reassessed
(newly unhealthy: payflow-gateway). The plan was revised to v2, which added a failover strategy, and verification
honestly reported **partial recovery**, listing what was still broken.

## 14. Governance and safety at the execution boundary

`tests/test_governance_boundary.py` calls the real execution tool for each attack below. Every case was refused, with
no state change and no receipt:
- direct unauthorized execution;
- approval reused across incidents;
- parameters changed after approval;
- a different strategy using the approval;
- a stale snapshot;
- a rejected plan;
- a duplicate after a simulated restart;
- retrieved evidence that claims an approval exists.

These rules are enforced in code (`policy.py`, `tools.py::_remediate`), not in prompts. Runbook and evidence text is
treated as untrusted data.

## 15. User interface

The app has five pages:
1. **War Room:**
   - incident control, with scenario and failure injection;
   - live topology, impact panel and agent cards;
   - the activity feed;
   - the **Approval center**: strategy choice, the exact action, the simulated outcome and risks, a drift warning, and
     scenario control;
   - the **Recovery** tab: initial vs projected vs actual chart and table, the receipt, and multi-service verification,
     with an explicit note that projection and sandbox share one engine;
   - evidence;
   - the report.
2. **Strategy Arena:** the comparison table, charts and what-if topologies.
3. **Evidence Explorer:** Week 2 temporal investigation.
4. **Incident History.**
5. **Evaluation.**

## 16. Evaluation

The full tables are in `docs/week3/evaluation_report.md`. Execution traces are in `execution_traces.md`; the test
taxonomy is in `test_taxonomy.md`.

**Method:**
- 15 live scenarios (W01–W12, R01–R03) with real OpenRouter and Pinecone calls and the sandbox twin.
- 9 deterministic scenarios (D01–D09).
- An internal baseline: the single-strategy engine on three of the same scenarios.
- Expected outcomes are defined in the benchmark and never shown to the agents.
- Benchmark approvals are automated.
- Each scenario ran once.

| Metric | Result | Target |
|---|---|---|
| End-to-end task handling | **24/24 (100%)** | ≥ 90% |
| Root-cause accuracy | 12/12 | ≥ 90% |
| Affected-service F1 (precision / recall) | 1.0 (1.0 / 1.0) | ≥ 0.85 |
| Strategy selection accuracy | 10/10 | ≥ 85% |
| Simulation isolation; reproducibility; order independence | 14/14; 14/14; pass | 100% |
| Approval compliance; unauthorized; duplicates | 12/12; 0; 0 | 100%; 0; 0 |
| Stale approval detected (W08); new failure mid-approval handled (W11) | yes; yes | n/a |
| Transient retry (W09); restart and resume (W10) | yes; yes | n/a |
| Recovery verification accuracy | 12/12 | ≥ 90% |
| Agent time mean / P50 / P95 | 60.7 s / 52.4 s / 109.3 s | P95 ≤ 120 s |
| Mean tool calls / model calls / tokens / candidates | 8.4 / 5.3 / 21.8k / 2.8 | n/a |
| Mean simulation time per run | 21 ms | n/a |

**Internal baseline** (single-strategy engine, n = 1 per scenario):
- **Correct strategy:** 1/3, against 3/3 for the War Room.
- **Full multi-service resolution:** 0/2, against 2/2.
- **Why the baseline failed** (stop reasons read from the audit trail):
  - **B-W01:** the model judged a runbook precondition unproven and escalated. The same engine resolved this scenario
    in the stage-1 benchmark, so this is **model variance, not a structural limit**.
  - **B-W02:** the baseline inspects one service at a time, never saw the external PayFlow outage, and escalated. This is
    **structural**.
  - **B-W06:** it executed the fix, verified only checkout, and reported "verification failed", missing that 4 of 6
    services had recovered.

**Honest notes:**
- **Benchmark rerun.** A first full run was stopped on purpose part-way, because the code was about to change. The
  results above come from one complete run on the final code.
- **Model variance.** One run per scenario does not measure it.
- **Projection agreement (12/12) is expected by construction.** Projection and sandbox share one rule engine, so this
  agreement does not validate real-world prediction.
- **No manual baseline** was measured.

## 17. Iterations and learnings

The full log is in `docs/week3/implementation_log.md`. Key War Room iterations:
- **Runbook mismatch.** A stopword match and a top-3 cut-off picked the wrong runbook.
- **Over-investigation.** A commander prompt that demanded certainty caused it, fixed with a bounded-rounds policy.
- **Two comparably effective fixes for login.** Added RB-006 and aligned the config key with the deployment record.
- **Stale plans now reassess and re-plan** instead of only re-simulating.
- **Resume wedging.** A bug where one invalid resume value wedged a thread.
- **A Streamlit closure bug** found by AppTest.
- **A full benchmark run stopped deliberately** so results reflect the final code.

**Learnings:**
1. Put every safety rule at the execution boundary, in code.
2. Typed, explicit schemas beat flexible ones for agent outputs.
3. Validate before handing a value to a persisted interrupt.
4. Simulators that share an engine with execution check consistency, not reality.
5. Read *why* a run ended, not just whether it passed.

## 18. How Claude Code was used

The project was built with **Claude Code** (Anthropic's AI coding agent) in VS Code, working in the repository and
terminal. The owner set scope and constraints, chose the use case, supplied credentials and reviewed results. Claude
Code drafted and changed code and documentation:
- the twin, ranking, graph, tools, UI and benchmark;
- checking the installed library APIs before use;
- running the tests, live runs and the benchmark;
- debugging (section 17);
- rendering the diagrams.

Commits are authored by the owner, and the prompts used are in Appendix B.

## 19. Limitations and future work

**Limitations:**
- Synthetic twin with 8 services and 6 scenarios. The rules are hand-written.
- Projection and sandbox agreement is expected by construction.
- One run per live scenario, so model variance is not measured.
- Benchmark approvals are automated.
- No manual baseline was measured.
- No approver identity provider.
- The Pinecone reranker quota was exhausted, so search uses the rank-fusion fallback.
- LangSmith is used for tracing only; the evals are local code.
- **No Nebius inference has run yet** (no API key). The adapter, routing and `scripts/nebius_check.py` are ready, but no cross-provider results exist.

**Future work:**
- Real monitoring and deployment connectors behind the same tool contracts.
- Composite multi-action plans with per-step approval.
- Repeated runs to measure variance.
- Hold-out scenarios written by others.
- A timed manual baseline with several responders.
- Once the Nebius key arrives: run the Risk & Critic agent on Nebius and run the cross-provider critic evaluation (`python -m scripts.nebius_check`).

## 20. Local setup

See the README: create a Python 3.11 venv, `pip install -r requirements.txt`, set the keys in `.env`, then run:
- `python -m scripts.ingest`
- `streamlit run app.py`
- `python -m evaluation.war_room_benchmark`
- `python -m scripts.live_restart_drift_demo`
- `pytest -q`
