# ChronoIQ War Room: 5-minute demo script and competition checklist

## Before recording (about 3 minutes, not filmed)
1. **Clean start:** delete `data/agent_state.sqlite` and `data/simulator_state.sqlite`.
2. **Start the app:** `streamlit run app.py`.
3. **Prepare incident B, the restart-and-change demo.** On the War Room page, start **INC-001 · Cascading checkout outage**.
   Wait until it pauses for approval, then **do not approve it**. Note its `WR-` id.
4. **Restart the application for real:** press Ctrl+C in the terminal, run `streamlit run app.py` again and reload the browser.
5. Keep `docs/week3/evaluation_report.md` and the **Evaluation** page ready.

**Labelling rule.** Anything started before recording is introduced on camera as *"started before recording"*. Benchmark
numbers are introduced as *"from the benchmark run on <date>"*. Nothing precomputed is presented as live.

## Script
| Time | Screen | Say / do | Proves |
|---|---|---|---|
| 0:00–0:20 | War Room header | "Cascading incidents break many services at once. Engineers have to find the origin and choose a fix they can't safely try. ChronoIQ War Room investigates with multiple agents, **simulates competing fixes on a digital twin**, and lets a human decide before anything changes." | Problem |
| 0:20–0:35 | Sidebar → **Start War Room** on INC-001 (**live**) | "This is a live run: real models through OpenRouter and real Pinecone retrieval against a simulated infrastructure." While it runs, explain the topology: 6 of 8 services unhealthy. | Live start |
| 0:35–1:20 | Agent cards, activity feed, impact | "The commander delegated, in parallel, to the investigator (temporal evidence search), the SRE agent (infrastructure inspection) and the impact agent. The investigator cites the config change that cut the pool from 100 to 20; the SRE agent sees orders-db at 100% utilisation. Impact analysis names orders-db as the origin." | Genuine multi-agent trace |
| 1:20–2:05 | **Strategy Arena** | "Three strategies, each simulated on the **same immutable snapshot**. Restoring the pool recovers 6 of 6. The obvious restart recovers 0 and briefly takes the gateway down. Ranking is multi-objective and computed in code; each explanation comes straight from the simulation output. Note that the live infrastructure version is unchanged: simulation never touches active state." | Competing simulations, isolation |
| 2:05–2:35 | Approval Center → Approve S1.1 | "Nothing has changed yet. I approve this exact strategy, bound to this infrastructure version." Click approve. | Human approval |
| 2:35–3:05 | Recovery tab | "This is a sandbox receipt. Verification checks **every affected service**: initial, projected and actual. Projection and sandbox agree, but they share one rule engine, so this checks consistency, not real production behaviour." | Receipt, multi-service verification |
| 3:05–4:15 | Sidebar → open **incident B** (*"started before recording; I restarted the app since"*) | "After a full application restart, the incident is still waiting with its evidence, strategies and simulations." Open **Scenario control** → **Inject payment processor outage**, then approve the old recommendation. "Execution is refused as **stale**. The War Room reassesses, finds PayFlow newly down, revises the strategies and asks me again." Approve the revised plan. "Partial recovery, and the recovery agent lists exactly what is still broken." | Persistent restart, dynamic failure recovery |
| 4:15–4:50 | **Evaluation** page (*"from the benchmark run on <date>"*) | Read the actual headline metrics: task handling, strategy selection, isolation, approval compliance, latency. Mention the deterministic governance tests. | Actual evaluation results |
| 4:50–5:00 | — | "I built it with Claude Code as a pair programmer: I specified, reviewed and tested; it drafted code. Investigate, simulate, decide, execute, verify." | AI-tool disclosure |

## Competition checklist
| Item | Where in the video | Live or precomputed |
|---|---|---|
| Successful cascading incident | 0:20–3:05 | Live |
| Genuine multi-agent investigation trace | 0:35–1:20 | Live |
| Competing strategy simulations | 1:20–2:05 | Live |
| Visible isolation of active state | 1:20–2:05 (unchanged infrastructure version) | Live |
| Human strategy approval | 2:05–2:35 | Live |
| Sandbox remediation receipt | 2:35–3:05 | Live |
| Multi-service recovery verification | 2:35–3:05 | Live |
| Dynamic incident change and recovery | 3:05–4:15 | Live (the incident was started before recording) |
| Persistent workflow restart | 3:05–4:15 | Real app restart done before recording, stated on camera |
| Actual evaluation results | 4:15–4:50 | Precomputed benchmark, labelled |

**Left out on purpose:** architecture slides, code walkthrough, Evidence Explorer, Incident History.

## Rehearsal timings
| Step | Measured |
|---|---|
| Live start until the approval pause (agent time, `scripts/live_restart_drift_demo.py` phase 1) | 43.5 s |
| Stale refusal → reassess → revised plan (phase 2) | 28.9 s |
| Approve → execute → verify → report (phase 3) | 12.1 s |
| Full on-camera UI rehearsal with a stopwatch | **Not yet done.** Must be rehearsed by the presenter before recording |

If a live model call takes over 60 s on camera, say so and cut to the persisted incident. Do not splice in another
run's result as if it were this one.
