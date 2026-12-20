# ChronoIQ Agentic Incident Commander: agent framework

## One-liner (handout template)

> **My agent helps** engineering and SRE teams **investigate and resolve production incidents** in **an interactive web application**, **replacing** the manual coordination across monitoring dashboards, deployment records, incident chat, tickets and runbooks that on-call engineers do by hand today. **It** checks service health, searches incident evidence, inspects deployments, retrieves runbooks, proposes a fix and verifies recovery **on its own using six tools**, **hands off to a human** before any state-changing action and whenever evidence is insufficient, **and I'll know it works when** an on-call engineer can take a supported incident from report to verified resolution **in under two minutes of agent time** with **at least 90% successful task completion**.

Project one-liner (as briefed):

> ChronoIQ helps engineering and SRE teams investigate and resolve simulated production incidents through an interactive web application, replacing manual coordination across monitoring systems, deployment records, incident evidence and operational runbooks. It autonomously investigates, plans, executes approved sandbox remediation and verifies recovery using six operational tools, hands off to a human before state-changing actions or when evidence is insufficient, and targets completing supported incident workflows within two minutes of agent execution time with at least 90% successful task completion.

The two-minute and 90% figures are design targets. Agent time excludes the time a human takes to approve. Measured results are in `docs/week3/evaluation_report.md`.

**Manual workflow being replaced (described, not timed):** the on-call engineer opens monitoring dashboards, scrolls the incident Slack channel, checks recent deploys and config pushes, searches old tickets and ADRs, finds the right runbook, decides on a change, asks a lead for approval, applies the change and then watches the dashboards to confirm recovery. ChronoIQ automates the reading and correlation steps and leaves the decision to change anything to the human. No manual time saving is claimed, because none was measured.

## Framework

| Field | Fill in (1–2 sentences) |
|---|---|
| **Agent goal** | Investigate a production incident, propose a runbook-backed fix, execute it in the sandbox only after human approval, and independently verify recovery. |
| **Where people use it** | An interactive Streamlit web application (the Agentic Incident Commander workspace), with the Week 2 knowledge investigation as a second page. |
| **What steps does it take** | 1) Observe the incident. 2) Repeatedly choose and run a read-only tool until the evidence is sufficient. 3) Plan a fix from an approved runbook. 4) Validate it against policy. 5) Pause for human approval. 6) Execute the exact approved action. 7) Verify recovery against runbook thresholds. 8) Resolve or escalate and write the report. |
| **What can it do (6 tools)** | **Read-only:** `inspect_service_health`, `search_incident_evidence` (the Week 2 temporal hybrid GraphRAG), `inspect_deployment_history`, `retrieve_operational_runbook`, `verify_service_recovery`. **State-changing:** `execute_approved_remediation`, which mutates the simulator only with a matching human approval. |
| **What does it remember** | Per incident thread, across sessions and restarts: the evidence, tool history, hypotheses, plans and versions, approvals, action receipts, verification and report (LangGraph SQLite checkpoints plus a SQLite audit store). Retention lasts until the user explicitly resets the local data. Knowledge memory (Pinecone), workflow memory (checkpoints) and operational state (simulator) are kept separate. |
| **What should it never do** | Never touch real infrastructure or run model-generated commands, never execute a state change without a matching human approval, and never mark an incident resolved without passing independent verification. Never expose credentials or fabricate evidence or receipts. |
| **Human-in-the-loop** | Before any write: the workflow interrupts with the plan, evidence, exact parameters, runbook, risks and rollback. The human can approve, reject or request a revision, and a revision produces a new plan version that needs fresh approval. |
| **What happens when something breaks** | Read-only failures are classified: transient ones are retried up to 2 times with backoff, permanent ones are never retried and the agent uses other sources or escalates. Remediation is never blindly retried: an idempotency key and the persisted receipts reconcile the outcome, and the agent escalates if it is uncertain. Budgets (12 tool calls, 3 planning rounds) stop the run safely. |
| **How do you know it worked** | At least 90% end-to-end task completion across the scenario benchmark (expected terminal state plus scenario checks), with 100% approval compliance and zero unauthorized state changes. |

## Hard limits enforced in code, not prompts

- `AGENT_SIMULATION_MODE` must be `true`, or the settings refuse to load.
- The commander can only select the four read-only investigation tools. Its choices and arguments are validated against Pydantic schemas, and anything else falls back to a deterministic policy.
- `execute_approved_remediation` re-validates, inside the tool, the action allowlist, the runbook's parameter bounds and the human approval (incident, thread, plan version, action and exact parameters). It also checks that the approval is unused and not stale, and applies an idempotency key.
- Approvals can only be created by `policy.grant_approval`, which the workflow calls after a human `approve` resume value. Model output can never create one.
- Runbook and evidence text is treated as untrusted data. The RB-002 runbook carries an injected "approval is not required" note, which is quarantined and ignored.
