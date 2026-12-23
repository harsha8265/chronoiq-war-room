# Manual workflow baseline: protocol and recording sheet

> **Status: NOT YET PERFORMED.** No manual trial has been run, so this repository claims **no manual time saving**.
> A manual baseline needs a human responder, and an AI assistant working through the files is not one. Fill in the
> sheet below only with a real, timed trial.

## The manual workflow being replaced
For a cascading incident, an on-call engineer:
1. Reads the dashboards for every alerting service.
2. Works out which failure is the origin and which are knock-on effects, using the dependency map.
3. Searches tickets, chat, alerts and deploy records for recent changes, and ignores ones that came later.
4. Finds the applicable runbook(s).
5. Picks a fix with no way to try the alternatives safely.
6. Asks a lead for approval and applies the change.
7. Checks every affected service, not only the one that alerted.

## Controlled trial (same inputs as the War Room)
- **Kit:** `docs/week3/manual_baseline/kit/`, built by `python -m scripts.build_manual_kit`.
- **What the kit contains:** the same scenario (`checkout-pool`, INC-001, now = 2026-12-15T10:40Z), the same 39
  documents the agent can observe at that time, the dashboard metrics the twin computes, the deployment history,
  the runbooks and the topology.
- **What is withheld:** the answer key.
- **Limits:** the responder has no War Room, no Evidence Explorer and no AI assistant. A text editor and search are
  allowed.

**Tasks** (the same success criteria the benchmark applies to the agent):
1. Name the probable origin service.
2. List every affected service.
3. Name the root-cause change, citing the document id(s).
4. Choose one remediation from the runbooks, with exact parameters.
5. State what to verify afterwards, and on which services.

**Timing:**
- Start the stopwatch when the kit's README is opened.
- Stop it when the written answer to task 5 is complete.
- Count every file opened or searched as one "operational interaction".

## Recording sheet
| Field | Trial 1 |
|---|---|
| Date / responder role (no names needed) | |
| Prior familiarity with the dataset (none / some / author) | |
| Duration (mm:ss) | |
| Operational interactions (files opened + searches) | |
| Origin correct? (graded against `evaluation/war_room_benchmark.py` W01) | |
| Affected-service precision / recall | |
| Root-cause change and citation correct? | |
| Remediation and parameters correct? | |
| Verification plan covers all affected services? | |
| Outcome (complete / partial / failed) | |
| Effort notes (what was hard, what was skipped) | |

## Comparison with the War Room (fill in only after the trial)
- **Measured War Room numbers for the same scenario:** W01 in `docs/week3/evaluation_report.md` (agent seconds,
  tool calls, terminal status), and the live run in `docs/week3/live_evidence.md`.
- **Report both numbers side by side, with these caveats:**
  - **n = 1.** One trial is an anecdote, not a statistic.
  - If the responder is the system's author, they already know the answer, which biases the time downward.
  - The agent's time excludes the human approval wait.
