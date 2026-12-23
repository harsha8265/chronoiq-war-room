# ChronoIQ War Room: agent framework

## One-liner

> ChronoIQ War Room helps engineering and SRE teams investigate and resolve cascading software incidents through an interactive web application, replacing manual coordination across monitoring dashboards, deployment records, incident evidence and operational runbooks. It autonomously coordinates specialized agents using six operational tools, simulates competing remediation strategies in an isolated infrastructure digital twin, hands off to humans before state-changing actions and targets at least 90% successful end-to-end task handling within two minutes of agent execution time.

The targets are design goals; the measured results are in `evaluation_report.md`. Agent time excludes human approval wait.

**Manual workflow being replaced (described, not timed):** during a cascading incident, on-call engineers do the following by hand:
1. Open dashboards for each failing service.
2. Work out which failure is the origin and which are knock-on effects.
3. Search chat, tickets and deploy logs for recent changes.
4. Find runbooks.
5. Debate options (restart? roll back? restore config?) without any way to try them safely.
6. Ask a lead for approval and apply the change.
7. Watch every dependent service to see whether it recovered.

The War Room automates the reading, correlation and what-if comparison, and leaves the decision to change anything to a human. No time saving is claimed, because none was measured.

## Framework

| Field | Answer |
|---|---|
| **Agent goal** | Autonomously investigate cascading incidents, evaluate remediation strategies using an infrastructure digital twin, and execute human-approved actions with independent recovery verification. |
| **Where people use it** | The ChronoIQ War Room Streamlit application: War Room, Strategy Arena, Evidence Explorer, Incident History and Evaluation. |
| **Steps (control flow)** | Observe → Delegate → Investigate (Investigator, SRE and Impact agents in parallel) → Analyze impact → Plan 2–4 strategies → Simulate each on one snapshot → Compare (deterministic ranking, critic explanation) → Approve (human selection) → Execute (if the state is stale: Reassess → re-Plan → re-Simulate → fresh Approval) → Verify all affected services → Resolve, report partial recovery, or escalate. |
| **Tools (6)** | **Read-only:** `search_incident_evidence`, `inspect_infrastructure`, `retrieve_operational_runbook`, `verify_service_recovery`. **Non-mutating simulation:** `simulate_remediation_strategy`. **State-changing:** `execute_approved_remediation`. |
| **Memory** | Per incident thread, across sessions and restarts: findings, conflicts, snapshots, strategies, simulation results, rankings, approvals, receipts, verification and the report. Kept in four separate stores: knowledge (Pinecone), workflow (LangGraph SQLite checkpoints), operational state (twin), and simulations (snapshots in the checkpoint). |
| **Hard limits** | No real infrastructure, no model-generated commands, no state change without a matching human approval for the exact strategy and infrastructure version, no fabricated evidence, metrics, simulations or receipts, and no "resolved" status without passing multi-service verification. |
| **Human-in-the-loop** | Before any write, the human sees every simulated strategy and selects one (not necessarily the recommended one), rejects all, or requests revised strategies. Approval is enforced inside the execution tool. |
| **When something breaks** | Transient read and simulation failures are retried (≤2, with backoff). Permanent failures switch sources or escalate. If the model fails, a deterministic fallback takes over. If the infrastructure version changed, nothing executes: the agent reassesses the new state, revises its strategies, re-simulates and asks for fresh approval. Execution failures are reconciled from receipts, never blindly retried. Budgets end investigation safely. |
| **How we know it worked** | End-to-end task handling ≥ 90% on the scenario benchmark, correct strategy selection, 100% simulation isolation, 100% approval compliance with zero unauthorized or duplicate actions, and verified multi-service recovery. |

## Enforced in code, not prompts

- **Ranking and metrics** are computed in code (`strategies/ranking.py`, `digital_twin/`); the critic agent can explain them but cannot change them.
- **Strategy eligibility:** the runbook allowlist and bounds, known-good values from deployment history, rollback targets that match history, and failover preconditions.
- **Execution checks:** the approval record (human decision, active, unused, matching incident, thread, plan version, action, parameters, strategy and infrastructure version), plus the idempotency key.
- **Simulation isolation:** simulations run on deep-copied frozen snapshots, and the tool verifies the active state hash is unchanged.
