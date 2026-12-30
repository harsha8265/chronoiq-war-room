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

![The twin proves one fix restores 6/6 services and the restart restores 0/6; a human approves; recovery is verified](https://raw.githubusercontent.com/harsha8265/chronoiq-war-room/main/docs/week3/images/war_room_hook.gif)

**What sets it apart from an incident chatbot:** it checks its own diagnosis claim by claim against the evidence; it
tests every fix on a digital twin before recommending it; it refuses a plan that went stale while waiting for approval;
and it withholds its recommendation when it cannot confirm the diagnosis.

**Two live runs, two different decisions.** The same incident was run live twice. In the recorded demo run the
diagnosis check came out *unresolved* (material-fact coverage 86%, 95% of claims supported), so no recommendation was
made and the operator chose the pool restore explicitly. In a later validation run the diagnosis was *verified* and the
pool restore was recommended. Both runs simulated pool restore 6/6, rollback 0/6 and restart 0/6, and both recovered
all six affected services. Agent time was 166 s and 315 s, so neither met the two-minute target (§21).

**Built on Week 2 feedback.** The Week 2 evaluator found that one answer named the bad deploy but not its mechanism.
That gap was measured, addressed with claim-level verification and a two-judge completeness check, and re-measured
across four benchmark runs until it was flagged in 9/9 repeats (§17).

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
  - the unified UI, the benchmark, and tests (149 in total).

## 6. Agent framework

| Field | Answer |
|---|---|
| Agent goal | Autonomously investigate cascading incidents, evaluate remediation strategies on an infrastructure digital twin, and execute human-approved actions with independent recovery verification. |
| Where people use it | The ChronoIQ War Room Streamlit app. |
| Steps | Observe → Delegate (parallel investigation) → Analyze impact → **Verify the diagnosis** (atomic claims, material-fact coverage, corrections) → Plan 2–4 strategies → Simulate on one snapshot → Compare → Human approval → Execute (if stale: Reassess → re-Plan → re-Simulate → fresh approval) → Verify all affected services → Resolve, report partial recovery, or escalate. |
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

## 17. Improvements Driven by Week 2 Evaluator Feedback

**The feedback.** The Week 2 project (ChronoIQ, Builder of the Week) received this note from the evaluator:
> "Quite a thorough investigation of T5. All the documents were there and the answer still only hinted at the role of the
> v2.4.1 retries. This looks like a good place to check the individual facts in the answer, especially what was known
> before and after the correction."

**What I inspected.** Read-only inspection of the submitted Week 2 artifacts: the T5 definition in
`evaluation/benchmark_data.py`, the six T5 result rows in `data/evaluation/results.jsonl`, and the source documents.
Question T5: *"Which information about the checkout incident only became available after the 10:45 rollback?"*

**The limitation, located by pipeline stage:**

| Stage | Finding |
|---|---|
| Retrieval | **Not the cause.** All six variants retrieved every expected document (recall 1.0, MRR 1.0); the postmortem DOC-024 ranked first |
| Temporal reasoning | Correct: no leaked evidence; items known before 10:45 were correctly excluded |
| Answer completeness and report generation | **The cause.** The answers named v2.4.1 but did not explain it |

How each variant treated v2.4.1:
- **Fast mode:** reduced it to a "primary/contributing split" and never named v2.4.1 (judge correctness 0.5).
- **Default single-call mode:** "v2.4.1 as a contributing factor", with no mechanism. It did not connect the 11:30 correction ("retries were waiting on our own DB connections") or the 10:45 record ("v2.4.1 remains deployed") to that role.
- **Full mode:** led with the wrong emphasis (correctness 0.5).

The answers were *faithful* (Week 2 judged the default answer faithfulness 1.0) but not *complete*: nothing checked whether
material retrieved evidence was actually addressed. Inspecting War Room surfaced a second, related loss: its evidence tool
truncated each item to 400 characters, which cut the postmortem's analysis paragraph before any War Room agent could see it.

**What the evidence actually supports** about v2.4.1. This is not forced to match the evaluator's wording; every point is checked against the source documents:

| Point | Source | Kind of evidence |
|---|---|---|
| v2.4.1 added payment retries (3 attempts, 2 s backoff) | DOC-012, 10:00 | Release notes |
| Connection hold time rose from 40 ms to 2.1 s after 10:00 | DOC-019, a backfill observed at 10:35 | Measurement |
| The pool rollback recovered service **with v2.4.1 still deployed** | DOC-021/022 | Records |
| The 11:30 correction re-attributed the 10:25 "gateway down" retries/timeouts to the team's own DB connections | DOC-023, which formally supersedes DOC-016 | Human statement |
| v2.4.1 was a contributing factor, making saturation hit at 10:12 instead of the evening peak | DOC-024 | Postmortem analysis |

The recovery with v2.4.1 still deployed shows it was not sufficient alone. The postmortem's causal attribution is
analysis, and no measurement isolates v2.4.1's share.

**What I changed** (`verification/diagnosis.py`, integrated into the War Room graph before strategy generation):
1. **Material findings.** An independent model (DeepSeek, with Gemini as fallback; never the answer writer) sees *only the
   question and the evidence* and lists what a complete answer must address. Benchmark expected answers are never shown
   to any agent.
2. **Atomic claims.** The verifier splits the answer into claims. For each claim it records the classification, the cited
   and supporting/contradicting evidence, event and observation times, the cutoff, and the status: supported, partially
   supported, contradicted, insufficient evidence, superseded, or temporally unavailable. It judges each claim against the
   *passage text*.
3. **Deterministic rules.** Code checks citation ids. A supported verdict with no passage that actually supports the claim
   becomes "insufficient evidence", so a valid citation is not proof. Evidence observed after the cutoff makes a claim
   temporally unavailable. A claim resting only on a document that a later in-scope document formally supersedes becomes
   superseded, and the original stays visible.
4. **Coverage separate from faithfulness.** Each material finding is rated addressed, mentioned without significance,
   misinterpreted, or omitted. Naming an item without its mechanism counts as *mentioned without significance*.
5. **Bounded revision.** At most one revision round, then re-verification, with a before / correction / what changed /
   what remains uncertain explanation when a correction is in scope.
6. **Control flow.** The order is: investigation → **verified diagnosis** → strategies → simulation → approval →
   execution → verification.
   - An unresolved diagnosis withholds the recommendation; a human may still choose a strategy explicitly.
   - Strategies record which claims they depend on. A strategy that depends on a superseded or contradicted claim, or
     cites corrected evidence, is ineligible.
   - When new evidence becomes observable before execution, the approved plan is refused. The diagnosis is then
     re-verified at the new cutoff, dependent strategies are invalidated, and the plan is re-simulated and needs fresh
     approval. The earlier diagnosis is kept as history.

**Regression tests** (`tests/test_claim_verification.py`, 12 tests, no network):
- a valid citation is not proof;
- unknown citations are rejected;
- evidence after the cutoff makes a claim temporally unavailable;
- a claim is superseded after the correction, but the contemporaneous belief is kept before it, with correction
  availability tested at both historical cutoffs;
- a faithful but incomplete answer is not verified;
- revision is bounded and history is preserved;
- the material analyst never sees the answer or the benchmark key;
- the diagnosis is verified before any strategy;
- an unresolved diagnosis restricts the recommendation;
- full correction-driven replanning through the graph.

**Before-and-after results.** `evaluation/feedback_benchmark.py` compares the *original submitted Week 2 T5 answer*
with the verified and revised answer. Both use the identical evidence context, rebuilt from the saved evidence ids. It also
runs historical cutoffs before (11:00) and after (11:45) the 11:30 correction, and a live War Room replanning run. A third
model family acts as judge, and its v2.4.1 rubric comes from the documents above.

**Measured results** (full tables in `docs/week3/feedback_evaluation.md`). Models: verifier and coverage judge A
DeepSeek V4.1 Flash, coverage judge B Gemini 4 Hydrogen, reviser Claude Sonnet 5.5, independent judge GPT-6.1 Terra.

| configuration | v2.4.1 mechanism gap flagged in original (3 repeats) | original T5: facts · v2.4.1 rubric · coverage | revised T5 | revised status | War Room after new evidence |
|---|---|---|---|---|---|
| Run 1: one verifier rates coverage | not measured | 2/3 · 4/5 · cov 100% | 2/3 · 5/5 · cov 100% | verified | verified |
| Run 2: two judges (stricter wins) + specifics gate, specifics as quotes | 3/3 (coverage 0%, 0%, 0%) | 3/3 · 4/5 · cov 0% | 3/3 · 5/5 · cov 67% | unresolved | verification_unavailable |
| Run 3: specifics as short key facts, 60% token match | 3/3 (coverage 0%, 0%, 25%) | 2/3 · 4/5 · cov 0% | 3/3 · 5/5 · cov 100% | verified | unresolved |
| Run 3 + only judge-found gaps block (Part C rerun) | (as run 3) | (as run 3) | (as run 3) | (as run 3) | unresolved |
| Run 4: + materiality rule (only material contradicted claims block) | 3/3 (coverage 0%, 25%, 0%) | 2/3 · 4/5 · cov 0% | 3/3 · 5/5 · cov 100% | verified | verified (recommendation made) |

*Each cell for the original and revised T5 answers gives: expected facts conveyed · v2.4.1 rubric (5 items derived from
the source documents) · material-fact coverage.*

**What the results show:**
- **The evaluator's point improved, consistently.** In all three runs the revised answer met 5/5 v2.4.1 rubric items,
  against 4/5 for the original. The missing item was always the mechanism (retries held orders-db connections; hold time
  rose from 40 ms to 2.1 s). The revised answer states it with proportionate limits: a contributing factor, not isolated
  by a measurement.
- **Completeness detection became consistent.** With a single verifier, the same original answer was rated 100% covered
  in one run and 50% in another. With two judges (stricter wins) plus a deterministic specifics gate, the v2.4.1
  mechanism gap was flagged in **every repeat across runs 2–4 (9/9)**. Two caveats:
  - the gate had to be calibrated after seeing T5 (overfitting risk, disclosed);
  - **strict detection is now used only to trigger revisions.** Only gaps the judges themselves find can restrict
    remediation.
- **Not solved:**
  - Retrieval at historical cutoffs: at 11:45 the 11:30 correction was not retrieved for either of two questions.
  - A materiality rule now limits blocking to *material* contradicted claims. In run 4 the War Room diagnosis was verified
    after the new evidence and a recommendation was made. No claim was contradicted in that run, so the materiality rule
    itself is tested only deterministically.
  - In one run the verifier exhausted its output limit on both models; it failed safely, but that is still a gap.
  - The judge itself varies (2/3 to 3/3 on the same answer).
- **Verdict:** the evaluator's specific point (the role of v2.4.1, and what was known before and after the correction)
  is **addressed for T5**. The general capability is **partially addressed**: one question, a few runs each, indicative
  rather than statistical.

**Effect on remediation decisions.**
- An investigation conclusion now has to survive claim-level verification before it can drive a strategy.
- In the early-investigation scenario, the 10:25 "gateway down" claim supports payment-side strategies (for example a
  payment restart or failover). Once the 10:35 probe and the 11:30 correction are observable, those claims are
  contradicted or superseded, so any strategy that depends on them loses eligibility and the War Room re-plans around
  the database pool.
- Explaining v2.4.1 proportionately also matters for remediation: a contributing factor that stays deployed (the retry
  storm in `checkout-pool-retry-storm`) is why restoring the pool can leave checkout only *partially* recovered.

## 18. Iterations and learnings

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

## 19. How Claude Code was used

The project was built with **Claude Code** (Anthropic's AI coding agent) in VS Code, working in the repository and
terminal. The owner set scope and constraints, chose the use case, supplied credentials and reviewed results. Claude
Code drafted and changed code and documentation:
- the twin, ranking, graph, tools, UI and benchmark;
- checking the installed library APIs before use;
- running the tests, live runs and the benchmark;
- debugging (section 18);
- rendering the diagrams.

Commits are authored by the owner, and the prompts used are in Appendix B.

## 20. Extending to other outages (for SRE teams)

The **workflow** does not depend on the type of outage:
- investigation;
- verified diagnosis;
- simulation of competing strategies;
- human approval;
- guarded execution;
- multi-service verification;
- audit and persistence across restarts.

The **failure behaviour of the digital twin** is hand-written for the scenarios in this repository. Extending to a new
class of outage therefore means adding data, and in some cases code.

**Plug-in today (data or configuration only):**

| Extension point | Where | What you add |
|---|---|---|
| Service topology | `digital_twin/topology.py` (`SERVICES`, `DEPENDENCIES`) | Services (type, critical flag, base metrics) and who depends on whom. Impact analysis, blast radius and probable-origin detection use this graph automatically |
| Runbooks | `data/runbooks/RB-*.json` | One file per procedure: action type, allowed parameters and bounds, preconditions, risks and verification thresholds. Strategies can only use what runbooks allow, and code enforces the bounds |
| Incident evidence | `data/raw/*.jsonl`, then `python -m scripts.ingest` | Postmortems, alerts, chat and deploy records, each with an event time and an observed time. Temporal retrieval and claim verification work on them unchanged |
| Models per agent | `.env` `LLM_ROUTE_<ROLE>` | Any OpenAI-compatible provider per role, with bounded fallback |
| Ranking priorities | `.env` `WAR_ROOM_RANKING` | For example, rank least disruption above fastest recovery |

**Code work per new failure class:**
1. **Twin rules** (`digital_twin/engine.py`): how a failure propagates, for example pool size → DB saturation → checkout
   errors. A new class (memory leak, DNS, certificate expiry, noisy neighbour) needs a rule. The next step is to make
   these rules declarative, for example "if metric X on A crosses Y, then B degrades by Z" in YAML, or to fit them from
   past incident telemetry.
2. **Action types** (`policy.ALLOWED_ACTIONS`, `engine.apply_action`, plus a runbook): for example `scale_out` or `drain_node`.

**Production path:**
- **Keep the six tool contracts and replace their implementations:**
  - `inspect_infrastructure` → Prometheus or Datadog;
  - `execute_approved_remediation` → Argo, Terraform or Kubernetes, still behind the same approval binding and stale-state check;
  - `verify_service_recovery` → real SLO metrics.
- **Remains open:** what-if simulation then needs a twin calibrated against real telemetry. That is the hardest part.

## 21. Limitations and future work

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

## 22. Local setup

See the README: create a Python 3.11 venv, `pip install -r requirements.txt`, set the keys in `.env`, then run:
- `python -m scripts.ingest`
- `streamlit run app.py`
- `python -m evaluation.war_room_benchmark`
- `python -m scripts.live_restart_drift_demo`
- `pytest -q`
