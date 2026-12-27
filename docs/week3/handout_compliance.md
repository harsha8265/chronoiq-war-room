# Week 3 handout compliance matrix

**Source:** *Mastering Agentic AI Certification, Week 3 Project: Build Your AI Agent* (The Gen Academy handout PDF, 10 pages).

**Scope:**
- **Part A** lists only requirements the handout states. No judging criteria are invented.
- **Part B** lists the additional competition requirements we set ourselves. They are not Academy requirements.

**Status values:** ✅ done and evidenced · 🟡 partial · ⬜ not done · 👤 must be done by the submitter.

## Part A: explicit handout requirements

**1. Pick a use case** (page 1)
- **Capability:** Bring your own use case: cascading-incident investigation and remediation in a digital twin.
- **Code:** whole repository.
- **Docs:** `project_report.md` §2.
- **Status:** ✅

**2. Pick a build track** (page 1)
- **Capability:** Track 2, code-heavy with LangChain and LangGraph.
- **Code:** `incident_commander/war_room.py`.
- **Docs:** `architecture.md`.
- **Status:** ✅

**3. Formalise the use case with the agent framework** (page 2)
- **Capability:** All nine framework fields are filled in.
- **Docs:** `agent_framework.md`.
- **Status:** ✅

**4. One-liner in the template form** (page 6)
- **Capability:** User, task, surface, manual workflow, tools, handoff, time target and success rate.
- **Docs:** `agent_framework.md` (one-liner).
- **Status:** 🟡
- **Gap:** the template asks what the manual workflow "costs them". The cost is described but **not measured**; the manual
  trial in `manual_baseline/protocol.md` has not been run.

**5. Rule: task completion, not single-shot accuracy** (page 6)
- **Capability:** The end-to-end benchmark grades the terminal outcome, the reason for stopping, and verification.
- **Code:** `evaluation/war_room_benchmark.py`.
- **Evidence:** the W/R scenarios in `evaluation_report.md`.
- **Status:** ✅

**6. Rule: state is decided** (page 6)
- **Capability:** Knowledge, workflow, operational and simulation memory, with documented scope and retention.
- **Code:** `war_room.py` (`SqliteSaver`), `simulator.py`.
- **Tests:** `test_mandatory_restart_and_resume`, `test_duplicate_execution_after_restart`.
- **Evidence:** `live_evidence.md` (three separate OS processes).
- **Docs:** `architecture.md` (memory and retention).
- **Status:** ✅

**7. Rule: write actions need a human; reads can be autonomous** (page 6)
- **Capability:** Six tools, classified as read-only, simulation or state-changing; approval is enforced inside the execution tool.
- **Code:** `policy.py`, `tools.py::_remediate`.
- **Tests:** `tests/test_governance_boundary.py` (10).
- **Evidence:** benchmark D05–D08 and approval compliance.
- **Status:** ✅

**8. Framework: agent goal** (page 7)
- **Docs:** `agent_framework.md`.
- **Status:** ✅

**9. Framework: where people use it** (page 7)
- **Capability:** Streamlit War Room app.
- **Code:** `app.py`, `ui/`.
- **Evidence:** AppTest smoke tests and screenshots.
- **Status:** ✅

**10. Framework: steps, in order** (page 7)
- **Capability:** observe → delegate → plan → simulate → compare → critic → approval → execute → verify → report, plus reassess and escalate.
- **Code:** `war_room.py::build_war_room`.
- **Tests:** `test_war_room_workflow.py`.
- **Docs:** `architecture.md` diagrams.
- **Status:** ✅

**11. Framework: 3 to 6 actions or tools, marked as lookup or change** (page 7)
- **Capability:** Exactly six tools, each classified.
- **Code:** `war_room_tools.py`, `tools.py`.
- **Tests:** `test_agent_tools.py`.
- **Docs:** `agent_framework.md`, `README.md`.
- **Status:** ✅

**12. Framework: what it remembers** (page 7)
- **Capability:** Per-incident thread state survives across sessions.
- **Code:** `war_room.py`.
- **Evidence:** `live_evidence.md`.
- **Status:** ✅

**13. Framework: what it should never do** (page 7)
- **Capability:** Hard limits enforced in code.
- **Code:** `policy.py`, `settings.py` (simulation mode only).
- **Tests:** `test_governance_boundary.py`.
- **Status:** ✅

**14. Framework: human-in-the-loop** (page 7)
- **Capability:** The human chooses a strategy, rejects, or asks for a revision, through LangGraph `interrupt`.
- **Code:** `war_room.py::n_approval`.
- **Tests:** `test_human_selects_alternative_strategy`, `test_rejection_and_revision`.
- **Evidence:** benchmark W05 and W07.
- **Status:** ✅

**15. Framework: what happens when something breaks** (page 7)
- **Capability:**
  - bounded retries
  - escalation on permanent failure
  - stale state leads to reassessment
  - execution failures reconciled from receipts
- **Code:** `war_room.py`.
- **Tests:** `test_transient_simulation_failure_retried`, `test_persistent_infrastructure_failure_escalates`.
- **Evidence:** benchmark W09, R01 and W11.
- **Status:** ✅

**16. Framework: how you know it worked** (page 7)
- **Capability:** Task-handling rate, plus the other benchmark metrics.
- **Docs:** `evaluation_report.md`.
- **Status:** ✅ (see the report for the measured values)

**17. Track 2 building block: LangChain tools** (page 8)
- **Capability:** `StructuredTool` registry and LCEL structured output.
- **Code:** `tools.py` (registry), `agents/llm.py`.
- **Tests:** `test_langchain_tool_registry`.
- **Status:** ✅

**18. Track 2 building block: LangGraph state machines** (page 8)
- **Capability:** `StateGraph` with conditional edges.
- **Code:** `war_room.py`.
- **Status:** ✅

**19. Track 2 building block: checkpointers for persistence** (page 8)
- **Capability:** `SqliteSaver`.
- **Code:** `war_room.py::get_graph`.
- **Tests:** the restart and resume tests.
- **Status:** ✅

**20. Track 2 building block: interrupts for human-in-the-loop** (page 8)
- **Capability:** `interrupt()` and `Command(resume=…)`.
- **Code:** `war_room.py`.
- **Status:** ✅

**21. Track 2 building block: LangSmith for tracing and evals** (page 8)
- **Capability:** Tracing is configured through `.env` (`LANGSMITH_TRACING`). Evaluations are written as code (pytest and the benchmark).
- **Code:** `.env.example`, `evaluation/`.
- **Status:** 🟡
- **Gap:** benchmark runs turn tracing off to save quota. No LangSmith *dataset or evaluator* was created; the evals are
  local code.

**22. "May use" Nebius Token Factory for at least one model call** (page 8)
- **Status:** 🟡, optional ("may use").
- **Capability:** a provider-agnostic model layer (`agents/providers.py`) with a Nebius Token Factory adapter. It uses the OpenAI-compatible endpoint `https://api.tokenfactory.nebius.com/v1/` and `json_schema` structured output, both checked against the current Nebius docs. It is enabled only when `NEBIUS_API_KEY` is set. Tests: `tests/test_llm_providers.py`. Live check: `scripts/nebius_check.py`.
- **Gap:** **no Nebius call has run yet**, because the API key has not been issued. All live inference so far is through OpenRouter.

**23. Deliverable: Google Doc explaining the build** (page 9)
- **Required content:** overview, datasets, vibe-coding prompts, iterations, learnings.
- **Source:** `docs/week3/project_report.md`, built by `scripts/build_week3_report.py`.
- **Status:** 👤
- **To do:** import `project_report.md` into Google Docs, check the formatting, and set sharing.

**24. Deliverable: video of 5 minutes or less** (page 9)
- **Required content:** walk through the app, explain the build, describe AI coding tool use, show a live demo.
- **Source:** `demo_script.md`.
- **Status:** 👤
- **To do:** rehearse, record, check that the length is ≤ 5:00, and upload.

**25. Deliverable: code on GitHub, link in the form** (page 9)
- **Repository:** `harsha8265/chronoiq-war-room`, pushed and merged into `main` on 2026-12-23.
- **Status:** 🟡
- **To do:** put the link in the submission form.

**26. Error handling and human-in-the-loop beyond the happy path** (page 9, "One last thing")
- **Evidence:** benchmark R01–R03, W05, W07–W11; `test_governance_boundary.py`.
- **Status:** ✅

**27. Architecture diagram available** (page 9)
- **Docs:** `docs/week3/images/wr_investigate.png`, `wr_decide.png`.
- **Status:** ✅

**28. Do not replicate the provided solutions** (page 10)
- **Status:** ✅
- **Note:** this is our own use case. The handout's linked solution documents were not consulted during this build.

**29. Submit before the deadline, through the form** (page 1)
- **Status:** 👤
- **Discrepancy:** the handout says **Sunday, August 30, 2026** for Builder of the Week and **September 16, 2026** for
  certification. The submitter confirmed the current cohort deadline as **Tuesday, December 29** (updated 2026-12-27; previously Dec 27); the PDF shows different dates.

## Part B: our additional competition requirements (not Academy requirements)

**1. Measured manual baseline**
- **Evidence:** `manual_baseline/protocol.md` and the kit.
- **Status:** ⬜. The trial has not been run, so no time saving is claimed.

**2. Dynamic agent behaviour across scenarios**
- **Evidence:** `execution_traces.md`, generated from the benchmark traces.
- **Status:** see that file.

**3. Changing environment during approval**
- **Code:** `war_room.py::n_reassess`.
- **UI:** "Scenario control" in the approval center.
- **Tests:** `test_new_failure_during_approval_is_not_executed_on_stale_plan`.
- **Evidence:** `live_evidence.md`, benchmark W11.
- **Status:** ✅

**4. Meaningful strategy comparison**
- **Code:** `strategies/ranking.py` (multi-objective, explanations).
- **Data:** `RB-006`.
- **Tests:** `tests/test_strategy_comparison.py`.
- **Evidence:** benchmark W12.
- **Status:** ✅

**5. Persistent state across a real restart**
- **Evidence:** `live_evidence.md` (three OS processes).
- **Status:** ✅

**6. Projected vs actual outcomes**
- **UI:** recovery tab (chart, comparison table, and the caveat that both use the same engine).
- **Evidence:** `live_evidence.md` phase 3.
- **Status:** ✅

**7. Governance at the execution boundary**
- **Tests:** `tests/test_governance_boundary.py`, 10 tests passing.
- **Status:** ✅

**8. Live integrations distinguished from mocks**
- **Docs:** `test_taxonomy.md`.
- **Status:** ✅

**9. Demo checklist and rehearsal**
- **Docs:** `demo_script.md`.
- **Status:** 🟡. The scripted timings are measured; the on-camera rehearsal is not done yet (👤).

**10. This matrix**
- **Status:** ✅

**11. Submission readiness**
- **Docs:** `submission_readiness.md`.
- **Status:** 🟡. Several steps are 👤.
