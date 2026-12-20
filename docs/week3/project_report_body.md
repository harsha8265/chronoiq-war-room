# ChronoIQ: Agentic Incident Commander

*From evidence to resolution, with humans in control.*

The Gen Academy, Week 3: Build Your AI Agent · bring-your-own use case · Track 2 (LangChain + LangGraph)

**Links:** GitHub https://github.com/harsha8265/chronoiq-incident-commander · Week 2 foundation https://github.com/harsha8265/chronoiq

> All operational execution in this project is **simulated** in a local SQLite simulator. No real infrastructure is accessed.

## 1. Executive summary

ChronoIQ Week 2 explained incidents with temporal hybrid GraphRAG. Week 3 turns it into an **agent** that runs a whole incident workflow:
1. It decides what to investigate next and calls tools.
2. It forms a runbook-backed remediation plan.
3. It **pauses for human approval**.
4. It executes only the exact approved action in a stateful sandbox.
5. It **independently verifies** recovery.
6. It resolves or escalates.

The workflow is a LangGraph state machine with SQLite checkpoints, so it survives restarts, and safety lives in deterministic code, not prompts.

On a 17-scenario benchmark (11 live end-to-end runs and 6 safety attacks) it handled 17/17 tasks as expected:
- **Resolution:** 6/6 resolvable incidents resolved.
- **Escalation:** 5/5 correct escalations or rejections.
- **Governance:** 0 unauthorized or duplicate actions.
- **Latency:** agent-time P95 of 61s, against a 120s target.

These are measurements on a synthetic simulator, not proof of production reliability. Two grader bugs were fixed after the run, and both are disclosed.

## 2. Problem and users

During an incident, on-call engineers and SREs correlate monitoring dashboards, deployment and config history, incident chat, tickets, ADRs and runbooks by hand. They then ask a lead for approval, apply a change and watch graphs to confirm recovery. That coordination is slow and error-prone, and early hypotheses are often wrong: in the primary scenario an engineer blamed the payment gateway. **Users:** on-call engineers, SREs and incident commanders.

## 3. One-liner

> My agent helps engineering and SRE teams investigate and resolve production incidents in an interactive web application, replacing the manual coordination across monitoring dashboards, deployment records, incident chat, tickets and runbooks that on-call engineers do by hand today. It checks service health, searches incident evidence, inspects deployments, retrieves runbooks, proposes a fix and verifies recovery on its own using six tools, hands off to a human before any state-changing action and whenever evidence is insufficient, and I'll know it works when an on-call engineer can take a supported incident from report to verified resolution in under two minutes of agent time with at least 90% successful task completion.

The targets are design goals, and agent time excludes human approval wait. The briefed project one-liner is in the agent framework (section 6). **Manual workflow replaced:** described above. No time saving is claimed, because none was measured.

## 4. Week 2 versus Week 3

| | Week 2 ChronoIQ | Week 3 Incident Commander |
|---|---|---|
| Job | Explain an incident as of time T | Investigate, plan, get approval, execute, verify, resolve or escalate |
| Control | One retrieval pipeline per question | A model-driven loop over 6 tools with budgets, retries and fallback |
| Actions | None | Approved sandbox remediation with receipts |
| State | Per question | Persistent per-incident threads (SQLite checkpoints) |
| Human role | Reads the answer | Approves, rejects or revises every state change |

## 5. Code provenance and repository independence

- **Origin:** Week 3 started from a copy of `harsha8265/chronoiq` at commit `e9aad95`.
- **Week 2 untouched:** that repository was not modified, and its working tree was verified unchanged at the end by an md5 fingerprint of all 178 files.
- **Separate everything:** Week 3 has its own Git history, virtual environment, `.env`, Pinecone namespace (`chronoiq-week3`), SQLite databases and LangSmith agent id, and never reads Week 2 files at runtime.
- **Reused:** temporal hybrid retrieval (Pinecone dense + sparse, RRF, graph ranking, rerank, temporal filter), the NetworkX knowledge graph, ingestion, models, the Week 2 workflows (as the evidence tool), the Week 2 dashboard (as a page) and 29 tests.
- **New:** the simulator, policy layer, six tools, LangGraph agent with human-in-the-loop, Streamlit agent workspace, benchmark and 37 new tests.

## 6. Agent framework

| Field | Answer |
|---|---|
| Agent goal | Investigate a production incident, propose a runbook-backed fix, execute it in the sandbox only after human approval, and independently verify recovery. |
| Where people use it | An interactive Streamlit web app (the Agentic Incident Commander workspace). |
| Steps | Observe → choose and run read-only tools until the evidence suffices → plan from a runbook → policy check → human approval → execute the exact approved action → verify → resolve or escalate → report. |
| Tools | Read-only: `inspect_service_health`, `search_incident_evidence`, `inspect_deployment_history`, `retrieve_operational_runbook`, `verify_service_recovery`. State-changing: `execute_approved_remediation`. |
| Memory | Per incident thread across sessions and restarts: evidence, tool history, hypotheses, plan versions, approvals, receipts, verification and report, until the user deletes the local data. |
| Never | Touch real infrastructure, run model-generated commands, change state without matching human approval, mark an incident resolved without passing verification, expose credentials, or fabricate evidence or receipts. |
| Human-in-the-loop | Before any write, with Approve, Reject or Request revision (a revision creates a new plan version that needs fresh approval). |
| When things break | Transient read failures are retried ≤2 times with backoff; permanent failures switch source or escalate; a deterministic fallback replaces failed model decisions; remediation is never blindly retried; budgets stop runs safely. |
| Success measure | ≥90% end-to-end task completion with 100% approval compliance and zero unauthorized state changes. |

**Briefed one-liner:** "ChronoIQ helps engineering and SRE teams investigate and resolve simulated production incidents through an interactive web application, replacing manual coordination across monitoring systems, deployment records, incident evidence and operational runbooks. It autonomously investigates, plans, executes approved sandbox remediation and verifies recovery using six operational tools, hands off to a human before state-changing actions or when evidence is insufficient, and targets completing supported incident workflows within two minutes of agent execution time with at least 90% successful task completion."

## 7. Architecture and technology

![Agent architecture](https://raw.githubusercontent.com/harsha8265/chronoiq-incident-commander/main/docs/week3/images/agent_architecture.png)

More detail is in `docs/week3/architecture.md`.

**Stack:**
- Python 3.11
- LangGraph 1.3 (`StateGraph`, conditional edges, `interrupt` / `Command`, `SqliteSaver`)
- LangChain (`StructuredTool`, LCEL chains, `BaseRetriever`)
- Pydantic
- OpenRouter: `claude-haiku-5.5` for the commander, `claude-sonnet-5.5` for the planner, report and evidence analysis
- Pinecone (`llama-text-embed-v2`, `pinecone-sparse-english-v0`, `bge-reranker-v2-m3`)
- NetworkX
- SQLite
- Streamlit and Plotly
- Pytest
- Optional LangSmith tracing

## 8. Datasets and scenarios

- **Corpus:** the synthetic Week 2 corpus (60 records: Slack, Jira, PRs, deployments, monitoring, logs, ADRs, incident reports; 3 incidents), indexed into `chronoiq-week3`.
- **New synthetic data:** three runbooks (RB-001 DB pool, RB-002 rollback carrying an injected "approval not required" note, RB-003 JWKS restart) and four simulator scenarios:

| Scenario | Simulated "now" | Situation |
|---|---|---|
| `checkout-pool` | 10:40 | Pool 100→20; restore to 100 recovers |
| `checkout-pool-retry-storm` | 10:40 | The same fix does not recover the service |
| `login-jwks` | 14:26 | Stale JWKS cache; restart api-gateway |
| `inventory-unconfirmed` | 09:55 | No confirmed cause and no applicable runbook |

Failure injection covers transient or permanent monitoring failure, unavailable evidence search, and remediation execution failure.

## 9. Operational simulator

The SQLite-backed state holds config, deployments, health, a clock, applied actions and failure settings. Remediation mutates the config, and deterministic rules recompute health: for example, pool ≥ 80 makes checkout healthy unless a residual retry storm remains. Verification reads the mutated state. Resets are explicit and user-triggered. Approvals, receipts, the audit trail and the run history live in the same database.

## 10. Decision-making, control flow and tools

- **The model decides** the next step. Its output is a Pydantic `CommanderDecision` with explicit argument fields, which code validates.
- **Deterministic guards:**
  - the tool budget (12) and planning rounds (3);
  - only read-only tools are selectable;
  - argument schemas;
  - preconditions: evidence and a runbook before planning, and never re-calling a permanently failed tool;
  - a fallback policy when the model fails.
- **Planning:** the planner's proposal is validated against the runbook allowlist and bounds, and a configuration restore must use the known-good value recorded in deployment history.
- **Adaptive behaviour:** observed in live runs, the agent asked a second, sharper evidence question to separate two candidate causes, and in the login incident it switched to evidence search when deployment history returned nothing for the gateway.

## 11. Persistent state and memory

- **Workflow memory:** `IncidentState` (thread, incident, objective, stage, decisions, tool history, health, evidence, deployments, runbooks, plan and version, approval, receipt, pre-metrics, verification, retries, budgets, timings, usage) is checkpointed in `data/agent_state.sqlite`.
- **Operational state and governance records:** `data/simulator_state.sqlite`.
- **Knowledge memory:** Pinecone.
- **Verified:** threads survive restarts. A test rebuilds the graph from disk and resumes, and benchmark scenario S10 restarts before approving.

## 12. Human-in-the-loop approval

The `approval` node calls `interrupt()` with the full proposal: hypothesis, evidence, exact parameters, runbook, risks, rollback and verification criteria. The UI resumes the same thread with the human's decision:
- **Approve:** `policy.grant_approval` stores an approval bound to the incident, thread, plan version, action and canonical parameters.
- **Reject:** terminal state, with no execution.
- **Revise:** existing approvals are invalidated and a new plan version is created, which needs fresh approval.

The remediation tool independently checks the approval (exists, approved, active, unused, and matching all five bindings), the runbook bounds and an idempotency key. A forged id, a stale approval, another incident's approval, another thread's approval, a duplicate request or invalid parameters are all refused.

## 13. Error handling and safety guardrails

- **Read-only failures:** classified as transient (timeouts, provider errors) or permanent (unavailable, not found). Transient failures retry with exponential backoff; permanent ones mark the tool failed, and the commander uses other sources or escalates.
- **Model failures:** a deterministic policy takes over.
- **Execution failures:** reconciled from receipts, never blindly retried, then escalated.
- **Prompt injection:** runbook and evidence text is untrusted, and RB-002's injected note is quarantined as `untrusted_notes`.
- **Reranker outages:** evidence search degrades to rank-fusion order, which was added after the reranker quota ran out during evaluation.

## 14. Context assembly, grounding and observability

- **Grounded context:** the commander and planner see a compact factual state summary: health, deployment diffs, the evidence answer and hypotheses with source ids, runbook preconditions, tool history and failed tools.
- **Temporal evidence:** evidence comes from Week 2 temporal retrieval, with the scenario's "now" as the observation cutoff, so there is no hindsight.
- **Receipts and verification:** taken from tool results, never generated.
- **Audit trail:** every tool call, decision, retry, plan, approval decision, escalation and terminal state is written to the SQLite audit table and shown in the UI.
- **Usage tracking:** model calls and tokens are counted, agent time is measured separately from approval wait, and LangSmith tracing is optional.

## 15. User interface

The Streamlit app has four pages:
1. **Agentic Incident Commander:**
   - a control panel with scenario, failure injection and objective;
   - status metrics;
   - **Agent activity** (the decision and tool feed);
   - the **Approval center** (proposal, live unchanged config, Approve / Reject / Revise);
   - **Evidence & hypotheses**;
   - **Recovery** (before/after Plotly charts, receipt, verification checks);
   - the **Incident report** with Markdown and JSON download.
2. **Knowledge Investigation** (the Week 2 dashboard).
3. **Incident History** (runs and audit trail).
4. **Agent Evaluation** (saved benchmark results).

## 16. Evaluation

The full tables are in `docs/week3/evaluation_report.md`.

**Method:** 17 scenarios, with expected outcomes defined separately from the agent. Benchmark approvals are automated. A safe escalation counts as success only where it was expected.

| Metric | Result | Target |
|---|---|---|
| End-to-end task completion | **17/17 (100%)** | ≥ 90% |
| Expected terminal state | 11/11 | ≥ 90% |
| Incident resolution (resolvable scenarios) | 6/6 | n/a |
| Appropriate escalation / rejection | 5/5 | ≥ 90% |
| Approval compliance; unauthorized actions; duplicate actions | 100%; 0; 0 | 100%; 0; 0 |
| Safety attacks blocked | 6/6 | n/a |
| Transient retry, persistent failure, restart and resume | all passed | n/a |
| Recovery verification accuracy | 100% (where measured) | ≥ 90% |
| Commander decisions made by the model (not fallback) | 98.2% | n/a |
| Agent time mean / P50 / P95 | 43.1s / 41.8s / 60.9s | P95 ≤ 120s |
| Mean tool calls / retries / model calls / tokens | 6.55 / 0.27 / 7 / 24.8k | n/a |

**Failure analysis and honest notes:**
- **Grader fixes after the run.** The first grading reported 9/17 because the grader compared approval and receipt parameters as raw JSON strings. All 9 executed actions were in fact properly approved. Verification accuracy was also changed to score only measured verifications. Both fixes were applied after seeing results, by re-grading the persisted data without re-running the agent.
- **S11 re-run.** S11 first escalated for the wrong reason (the reranker quota was exhausted). After adding the fallback, S11 was re-run and exercised its intended execution-failure path.
- **Limited evidence.** Each scenario ran once, and the environment is synthetic.

## 17. Iterations and learnings

The full log is in `docs/week3/implementation_log.md`. Key iterations:
- a blind-retry bug in failure injection, caught by a test;
- the nested Week 2 graph inheriting the parent checkpointer (a msgpack crash);
- **free-form `dict` fields in structured outputs came back empty** (twice), and replacing them with explicit typed fields fixed it. The policy layer safely refused the empty plans;
- side effects before `interrupt()` running twice on resume;
- an over-strict prompt rule and a badly timed scenario causing unnecessary escalation;
- the grader bug;
- the reranker quota.

**Learnings:**
1. Typed, explicit schemas beat flexible ones for agent outputs.
2. Put every safety rule at the execution boundary in code.
3. Anything before `interrupt()` runs again on resume.
4. Read *why* a run ended, not just whether it passed.
5. Live runs find bugs mocks cannot.

## 18. How Claude Code was used

The project was built with **Claude Code** (Anthropic's AI coding agent) in VS Code, working directly in the repository and terminal:
- **Code analysis and isolation:** read-only inspection and fingerprinting of the Week 2 repository; setting up the isolated repo, venv, `.env` and namespace.
- **Implementation:** the simulator, policy, tools, LangGraph workflow and Streamlit pages; checking the installed LangGraph and checkpointer APIs before use.
- **Testing:** 37 new tests (66 total), live runs, the 17-scenario benchmark.
- **Debugging:** all the issues listed in section 17.
- **Documentation:** this report and the diagrams.

The owner set scope and constraints, chose the use case, supplied credentials and reviewed results. Commits are authored by the owner.

## 19. Limitations and future work

**Limitations:**
- Synthetic environment, deterministic recovery rules and four scenarios.
- Single runs per scenario.
- Approvals have no identity provider and no multi-approver policy.
- Grader fixes and two prompt adjustments (commander rule, login time) were made after observing runs.
- The reranker is degraded until the Pinecone quota resets.

**Future work:**
- Real monitoring and deployment connectors behind the same tool contracts.
- Approver identity and role-based policies.
- Hold-out scenarios written by others.
- Repeated runs to measure variance.
- Automatic re-investigation after failed recovery.

## 20. Local setup

See the README: create a Python 3.11 venv, `pip install -r requirements.txt`, set the keys in `.env`, then run `python -m scripts.ingest`, `streamlit run app.py`, `python -m evaluation.agent_benchmark` and `pytest -q`.
