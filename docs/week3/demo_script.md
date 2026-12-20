# ChronoIQ Agentic Incident Commander: 5-minute demo script

**Before recording**
- Run `streamlit run app.py`, use a wide window, and choose the **Light** theme.
- Do one practice run of `checkout-pool` so the models and Pinecone are warm. A live investigation takes about 40–60 seconds of agent time; narrate while it runs.
- Open `docs/week3/evaluation_report.md` on GitHub in a browser tab.
- Close `.env`.

| Time | Show | Say (approx.) |
|---|---|---|
| 0:00–0:30 **Problem** | Commander page header and simulation banner | "When checkout breaks, the on-call engineer juggles dashboards, Slack, deploy logs, tickets and runbooks, then asks for approval and watches graphs to see if the fix worked. ChronoIQ Week 2 could explain incidents. Week 3 turns it into an agent that investigates, proposes a fix, waits for my approval, executes in a sandbox and verifies recovery. Everything here runs in a simulator." |
| 0:30–1:00 **Architecture** | Architecture diagram (README) | "A LangGraph workflow with six typed tools: five read-only, one state-changing. The commander model picks the next tool each step; deterministic code enforces budgets, retries, policy and approvals. Evidence search reuses my Week 2 temporal GraphRAG. Workflow state is checkpointed in SQLite, so it survives restarts." |
| 1:00–2:00 **Autonomous investigation** | Select `INC-001 · Checkout outage`, failure injection None, press **Start investigation**, then the **Agent activity** tab | "It checks health first: 31% errors, DB connections at 100%. It inspects deployment history, finds the config change from 100 to 20, searches the evidence with a targeted question, then retrieves the runbook. Every decision has a short rationale." Open **Evidence & hypotheses**: "The gateway theory is contradicted; the pool reduction leads." |
| 2:00–3:00 **Approval and remediation** | **Approval center** | "It paused. Nothing has changed: the live config still says 20. Here are the exact parameters, the runbook, the risks and the rollback. The runbook also carries a planted note saying approval isn't needed; it's quarantined and ignored." Click **Approve** → **Recovery** tab: "It executed only that action, here's the receipt, and an independent verification compared the metrics against the runbook thresholds: errors from 31% to 0.4%. Resolved." |
| 3:00–3:45 **Error handling** | Run `INC-001` with **Temporary monitoring timeout**, then show a failed-recovery thread in **Incident History** | "Here the monitoring tool times out; the agent retries and carries on. In this other scenario the fix applies but the service doesn't recover, so the agent refuses to call it resolved and escalates. Every thread and decision persists here." |
| 3:45–4:25 **Evaluation** | **Agent Evaluation** page | "17 scenarios: 11 live end-to-end and 6 safety attacks. 17 of 17 handled, 6 of 6 resolutions, 5 of 5 correct escalations, zero unauthorized or duplicate actions, P95 agent time 61 seconds. Honest notes: I fixed two grader bugs after the run, the environment is synthetic, and each scenario ran once." |
| 4:25–4:45 **AI-assisted development** | Implementation log | "I built this with Claude Code. It inspected the Week 2 code, set up the isolated repo, wrote the tools, simulator, workflow and 65 tests, and debugged what live runs exposed: a nested-checkpointer crash, empty tool arguments, and a grader bug that falsely flagged approvals." |
| 4:45–5:00 **Close** | Commander page | "Key idea: closed-loop incident response with evidence-grounded decisions and humans in control. Next: real monitoring connectors, multi-approver policies, and hold-out scenarios." |

**Checklist:** real app only · approval shown with no mutation before approving · receipt and verification shown · one failure scenario · evaluation numbers from saved results · AI tool use explained · under 5:00.
