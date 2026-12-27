# Vibe-coding prompts used (actual)

These are the instructions the project owner gave Claude Code during Week 3, quoted as given (spelling unchanged).

## 1. Master prompt

A single structured prompt titled **"CHRONOIQ — AGENTIC INCIDENT COMMANDER / THE GEN ACADEMY — WEEK 3 PROJECT"**, with the Week 3 handout PDF attached. It opens:

> Act as a Principal AI Architect, Machine Learning Engineer, Agentic AI Engineer, Full-Stack Python Developer and AI Evaluation Engineer. My Week 2 project, ChronoIQ, has already been successfully submitted to The Gen Academy. For Week 3, build an advanced agentic application called: ChronoIQ — Agentic Incident Commander […] Do not build a generic chatbot. Do not simply add more LLM prompts to the Week 2 project. Build an actual autonomous agent capable of investigating an incident, deciding what to do next, proposing remediation, executing explicitly approved sandbox actions and verifying whether the incident was resolved.

Its 36 sections, verbatim headings:
1. Role and project objective
2. Separate Week 3 repository: strict requirement
3. Existing Week 2 project discovery
4. Create independent local project in VS Code
5. Git commit authorship requirements
6. Environment and infrastructure isolation
7. Project overview
8. Mandatory project one-liner
9. Primary real-world use case
10. Complete technology stack
11. The Gen Academy agent framework
12. Agentic system architecture
13. Operational tool inventory
14. Stateful incident simulator
15. Persistent agent state and memory
16. Human-in-the-loop approval
17. Error handling and recovery
18. Agent policy and safety guardrails
19. Specialized agents and prompts
20. Context assembly and evidence grounding
21. Streamlit application and user experience
22. Observability and audit trail
23. End-to-end agent evaluation
24. Evaluation metrics
25. Optional baseline comparison
26. Automated testing
27. Suggested repository structure
28. Environment configuration
29. The Gen Academy Week 3 documentation
30. Five-minute video demonstration
31. Independent GitHub submission
32. Development time management
33. Definition of done
34. Final assignment requirements cross-check
35. Development behavior
36. Start implementation now

Key requirements it set, quoted: *"Use deterministic logic for: Authorization, Input validation, State mutation, Retry limits, Idempotency, Metric calculations, Temporal eligibility. Do not implement operational safety only through prompts."* and *"Never mark an incident as resolved merely because the remediation tool returned success. Recovery requires independent verification."*

## 2. Follow-up instruction (verbatim)

> Ignore the dates.. [deadline date omitted] .. make sure to create a new repo for the week3 and not change anything in week2 repo code..

## 3. War Room master prompt (summary)

The "CHRONOIQ WAR ROOM — THE GEN ACADEMY — WEEK 3 FINAL PROJECT" prompt asked me to evolve this repository into **ChronoIQ War Room — Multi-Agent Digital Twin Intelligence for Incident Response** ("Investigate. Simulate. Decide. Execute. Verify.") on a feature branch. It specified:
- a digital twin with immutable snapshots and isolated what-if simulation;
- 2–4 competing strategies compared in a Strategy Arena, with blast-radius analysis;
- the commander, investigator, SRE, impact, strategy, critic and recovery roles;
- six tools;
- human strategy selection with stale-state checks;
- multi-service verification with partial recovery;
- a unified UI, a benchmark of at least 10 live scenarios plus safety scenarios, and an internal baseline comparison.

Constraints it repeated: do not modify Week 2, fabricate nothing, run no real production operations, add no AI attribution in commits, and push, merge or rename only with approval.
