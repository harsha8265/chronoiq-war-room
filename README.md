# ChronoIQ War Room

**Multi-Agent Digital Twin Intelligence for Incident Response**

*Investigate. Simulate. Decide. Execute. Verify.*

![ChronoIQ War Room: the twin proves one fix restores 6/6 services and the tempting restart restores 0/6; a human approves; recovery is verified on every service](docs/week3/images/war_room_hook.gif)

**The problem.** In a cascading outage, the obvious fix (restart the loudest service) often does nothing, and you only find out after you have tried it in production.
**What's different.** Before recommending anything, the War Room checks its own diagnosis statement by statement against the evidence, then tests every candidate fix on a digital twin of the infrastructure. A human approves, and recovery is verified on every affected service.
**The proof.** In the live run above, restoring the database pool recovers 6/6 affected services in simulation; rolling back and restarting recover 0/6. The approved fix then recovered all six. [Two live runs](#two-live-runs-two-different-decisions) show the safety check making different decisions on different evidence.

**Built on feedback.** The Week 2 evaluator found that one answer named the bad deploy but not its mechanism. I measured that gap, built claim-level verification and a two-judge completeness check to catch it, and re-measured across four benchmark runs until the gap was flagged in 9/9 repeats ([details](docs/week3/feedback_evaluation.md)).

ChronoIQ War Room helps engineering and SRE teams resolve cascading software incidents. Specialised agents investigate together, and an infrastructure **digital twin** simulates competing remediation strategies in isolation, before anything is executed (**simulate before you execute**). A human selects and approves a strategy. Only that exact action is executed in the sandbox, and recovery is verified independently across every affected service.

> ⚠️ All infrastructure, simulations and remediation use a **simplified, synthetic, rule-based digital twin** that runs locally. No real systems are accessed, and simulations are not guarantees of production behaviour.

The Gen Academy, Week 3 ("Build Your AI Agent"): bring-your-own use case, Track 2 (LangChain + LangGraph). It builds on the Week 2 ChronoIQ temporal GraphRAG investigator (Builder of the Week).

**▶ [Watch the demo video (4:54)](https://drive.google.com/file/d/10C_SaWHxIMUkOMgZcQr5AtmMGAYNd9ky/view?usp=drive_link)**

Docs: [project report](docs/week3/project_report.md) · [agent framework](docs/week3/agent_framework.md) · [architecture](docs/week3/architecture.md) · [evaluation report](docs/week3/evaluation_report.md) · [demo script](docs/week3/demo_script.md)

## What makes it different

| A typical incident assistant | ChronoIQ War Room |
|---|---|
| Writes a confident diagnosis | **Checks its own diagnosis** statement by statement against the evidence: supported, contradicted, superseded by a later document, or not yet observable at the time |
| Recommends whatever looks plausible | **Tests every fix on a digital twin first**; the recommendation is the one the simulation shows works |
| Always gives an answer | **Withholds its recommendation when the diagnosis is unresolved**: the human must choose explicitly |
| One agent proposes one fix | An Incident Commander delegates to Investigator, SRE and Impact agents **in parallel**, and consolidates their findings with deterministic conflict checks |
| The fix is a guess | 2–4 runbook-backed strategies are **simulated on one immutable snapshot**, then ranked deterministically by recovery, disruption, speed and blast radius |
| "Approve?" | The human sees projected outcomes, can **choose any eligible strategy**, reject, or request revisions |
| "Action succeeded" | An independent **multi-service verification** reports resolved, partially recovered or escalated, and compares projected with actual outcomes |
| Approvals can go stale | Each approval is bound to the infrastructure version it was simulated on; if the infrastructure changes, the plan is **re-simulated** and needs fresh approval |

## Architecture

**Investigate:** the commander delegates, and the agents investigate in parallel.

![Investigate](docs/week3/images/wr_investigate.png)

**Decide and act:** simulate before you execute.

![Decide and act](docs/week3/images/wr_decide.png)

The **Incident Commander engine** (the `incident_commander/` package) is the internal LangGraph orchestration layer: stateful graph, SQLite checkpoints, `interrupt()` approvals, policy, idempotency and audit. The War Room extends it in `incident_commander/war_room.py`. The original single-strategy workflow (`workflow.py`) is kept only as an internal evaluation baseline.

**Six agent-facing tools**

| Tool | Classification |
|---|---|
| `search_incident_evidence`: Week 2 temporal hybrid GraphRAG (Pinecone dense + sparse, RRF, graph, temporal cutoff) | read-only |
| `inspect_infrastructure`: health, configuration, deployments, topology and impact analysis | read-only |
| `retrieve_operational_runbook`: approved procedures, preconditions, risks and verification criteria | read-only |
| `simulate_remediation_strategy`: what-if on an isolated snapshot clone | non-mutating simulation |
| `execute_approved_remediation`: the exact approved strategy only (approval, strategy, infrastructure version and idempotency are checked in the tool) | **state-changing** |
| `verify_service_recovery`: every affected service against thresholds | read-only |

**Digital twin.**
- **Topology:** 8 services (gateway, auth, checkout, payment, inventory, order queue, orders-db, external PayFlow) in a NetworkX graph. An edge A→B means "A depends on B", so failures propagate against the edge direction.
- **Engine:** a deterministic rule engine iterates to a fixed point, with a cap, so the payment↔queue cycle converges.
- **Simulation:** immutable hashed snapshots, a bounded 4-step simulation horizon, and documented metrics. The recovered ratio is the number of affected services that are healthy at the end of the horizon divided by the number affected; disruption is the count of (service, step) pairs worse than baseline.

**Memory.**
- **Knowledge:** the Pinecone corpus, namespace `chronoiq-week3`.
- **Workflow:** LangGraph checkpoints, `data/agent_state.sqlite`.
- **Operational and simulation state, approvals, receipts and the audit trail:** `data/simulator_state.sqlite`.

All of it persists across restarts until you delete the files.

## Evaluation

### Two live runs, two different decisions

The same checkout-pool incident, run live twice with real models (the twin is synthetic):

| | Recorded demo run | Validation run |
|---|---|---|
| Diagnosis check | **Unresolved**: material-fact coverage 86%, 95% of claims supported, after 1 revision | **Verified**: coverage 86% after 1 revision, no blocking gaps |
| Recommendation | **Withheld**; the operator chose the pool restore explicitly | **Pool restore recommended** |
| Simulation | Pool restore 6/6 · rollback 0/6 · restart 0/6 | Pool restore 6/6 · rollback 0/6 · restart 0/6 |
| Outcome | Recovered, verified on all 6 affected services | Recovered, verified on all 6 affected services |
| Agent time | 166 s | 315 s (one verifier call hit its output limit and fell back to a second model) |

The verification step is not a rubber stamp: when it cannot confirm the diagnosis, the system stops recommending. Neither run meets the two-minute target; see [Known limitations](#known-limitations).

The full results, with denominators and limitations, are in [docs/week3/evaluation_report.md](docs/week3/evaluation_report.md). The benchmark covers live end-to-end scenarios (cascade, independent payment outage, multiple failures, misleading hypothesis, wrong strategy choice, partial recovery, rejection, stale state, a new failure during approval, comparable strategies, transient and persistent failures, restart, prompt injection), deterministic simulation and governance checks, and an internal baseline comparison against the original Incident Commander workflow.

**More evidence:**
- [Live restart and changing-environment run](docs/week3/live_evidence.md): three separate processes, with a PayFlow outage
  injected while approval was pending. The stale plan was refused, reassessed, re-planned, and verification reported
  partial recovery.
- [Execution traces](docs/week3/execution_traces.md): different incidents take different agent and tool paths.
- [Test taxonomy](docs/week3/test_taxonomy.md): which tests use mocks, which are deterministic, and which are live.
- [Handout compliance matrix](docs/week3/handout_compliance.md).

## Extending to other outages (for SRE teams)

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

## Setup (Windows PowerShell)

```powershell
git clone https://github.com/harsha8265/chronoiq-war-room.git
cd chronoiq-war-room
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # set OPENROUTER_API_KEY and PINECONE_API_KEY
python -m scripts.ingest    # index the synthetic evidence corpus (namespace chronoiq-week3)
streamlit run app.py        # War Room · Strategy Arena · Evidence Explorer · Incident History · Evaluation
```

```powershell
pytest -q                                   # 149 offline tests (deterministic + mocked models)
python -m evaluation.war_room_benchmark     # live benchmark + internal baseline comparison
python -m scripts.live_restart_drift_demo   # live run across 3 processes: restart + infrastructure change mid-approval
```

## Provenance

This repository started from the Week 2 project (`harsha8265/chronoiq` at commit `e9aad95`, unchanged) and was then extended in two stages: the Incident Commander engine, then the War Room. Reused from Week 2: temporal retrieval, the knowledge graph, ingestion, models, the investigation workflows (inside the evidence tool), the evidence UI and 29 tests. Week 2 docs are in `docs/week2/`.

## Known limitations

- The digital twin is synthetic and rule-based (8 services, 7 scenarios). Sandbox execution uses the same rules as simulation, so their agreement does not prove real-world accuracy.
- Each benchmark scenario is run once, so model variance isn't measured.
- Approvals have no identity provider and no multi-approver policy.
- The Pinecone reranker quota was exhausted during development; evidence search degrades to rank-fusion order and says so.
- **Latency vs the two-minute target:** the War Room benchmark (P95 109 s) was measured before diagnosis verification was added. Verification adds several model calls, and the recorded demo incident took 166 s of agent time, so the two-minute target is not met with verification on.
- The completeness check was calibrated on one benchmark question (T5); see `docs/week3/feedback_evaluation.md`.

## License

MIT. See [LICENSE](LICENSE).
