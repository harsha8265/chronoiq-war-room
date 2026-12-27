# Final submission readiness: ChronoIQ War Room

There is one project, **ChronoIQ War Room**. The Incident Commander is its internal engine, not a separate submission.

## Ready in the repository
- **Code:**
  - War Room graph, digital twin, ranking, governance and UI.
  - 129 pytest tests (see `test_taxonomy.md`).
  - Live benchmark: `evaluation_report.md`.
  - Live restart and changing-environment evidence: `live_evidence.md`.
- **Documentation:** `project_report.md` (the source for the Google Doc), `agent_framework.md`, `architecture.md`,
  `evaluation_report.md`, `demo_script.md`, `implementation_log.md`, `vibe_coding_prompts.md`, `handout_compliance.md`,
  `war_room_upgrade_plan.md`.
- **AI coding tool disclosure:** `project_report.md` ("How Claude Code was used") and `vibe_coding_prompts.md`. Commit
  messages carry no AI attribution, as you asked; the disclosure lives in the documentation, where the handout asks for it.
- **Git authorship:** a repo-local identity (`harsha8265`). The author and trailers are checked after every commit.
- **Week 2 untouched:** `harsha8265/chronoiq` stays at `e9aad95`. The md5 fingerprint of all 178 files is unchanged; it is re-checked before every commit.
- **No secrets in Git:** `.env`, SQLite state, run logs, `demo/` and the live-demo thread pointer are all gitignored.

## Steps only you can do
1. **Deadline: Tuesday, Dec 29**, as stated by you on 2026-12-27 for the current cohort (moved from Dec 27). The handout PDF shows different dates (Aug 30 / Sep 16, 2026).
2. **Git actions: done on 2026-12-23.** `feature/chronoiq-war-room` was pushed and fast-forward merged into `main`, and
   the repository description was updated. The repository was renamed from `chronoiq-incident-commander` to **`chronoiq-war-room`** (https://github.com/harsha8265/chronoiq-war-room); GitHub redirects the old URL.
3. **Optional: run the manual baseline** using `docs/week3/manual_baseline/protocol.md`, with a stopwatch, if you want a
   measured comparison. Until then, the documents claim no time saving.
4. **Rehearse and record the video** using `demo_script.md`:
   - keep it to ≤ 5:00, and check the length of the final file;
   - label the incident you prepared beforehand and the benchmark numbers as precomputed;
   - say how Claude Code was used.
5. **Create the Google Doc:**
   - import `docs/week3/project_report.md`;
   - check the tables and images; the images live in `docs/week3/images/` and need uploading;
   - set link sharing so reviewers can view it.
6. **Submit the form** (link in the handout) with the Google Doc, video and GitHub links.
7. **Optional: rotate the API keys** after submission if any key was shown on screen while recording.

## When the Nebius API key arrives
1. Add `NEBIUS_API_KEY=` to `.env`. Never commit it.
2. Run `python -m scripts.nebius_check --list-models` and pick a model that supports structured output.
3. Set `NEBIUS_CRITIC_MODEL=<model>` in `.env`. The Risk & Critic agent then tries Nebius first, with OpenRouter as the
   fallback.
4. Run `python -m scripts.nebius_check --model <model>`. This live cross-provider critic evaluation writes
   `docs/week3/evidence/cross_provider_critic.json`.
5. Re-run the benchmark if you want the War Room numbers measured with the Nebius critic.

## Not done, and stated as not done
- Manual baseline trial (Part B §1).
- On-camera rehearsal timing.
- LangSmith datasets or evaluators (the evals are local code); Nebius Token Factory: the adapter is ready, but no Nebius inference has run, because the key is pending.
- The Google Doc, the video and the Academy submission. (The code is on GitHub `main`.)
