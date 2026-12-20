# ChronoIQ: Agentic Incident Commander

*From evidence to resolution, with humans in control.*

A human-governed autonomous incident-response agent. It investigates a production incident by choosing its own tools step by step, proposes a runbook-backed fix, **pauses for human approval**, executes only the exact approved action in a **stateful sandbox simulator**, **independently verifies recovery**, and then resolves or escalates.

> ⚠️ All operational execution is **simulated** in a local SQLite simulator. No real infrastructure is ever accessed.

The Gen Academy, Week 3 ("Build Your AI Agent"): bring-your-own use case, Track 2 (LangChain + LangGraph).

Docs: [agent framework](docs/week3/agent_framework.md) · [architecture](docs/week3/architecture.md) · [evaluation report](docs/week3/evaluation_report.md) · [project report](docs/week3/project_report.md) · [demo script](docs/week3/demo_script.md)

## How it differs from Week 2

| Week 2 ChronoIQ (RAG) | Week 3 Incident Commander (agent) |
|---|---|
| Answers "what happened, and what was known at time T?" | Decides what to investigate next, which tool to call, whether evidence suffices, and what to fix |
| One retrieval pipeline per question | A model-driven loop over 6 typed tools, with budgets, retries and fallbacks |
| Recommends; never acts | Executes approved sandbox remediation, then verifies the outcome independently |
| Stateless per question | Persistent per-incident workflow state (LangGraph SQLite checkpoints) that survives restarts |
| No write actions | A human approves, rejects or revises every state-changing action |

**Provenance:** this repository started from a copy of the Week 2 project (`harsha8265/chronoiq` at commit `e9aad95`). Reused: temporal hybrid retrieval (Pinecone dense + sparse, RRF, graph ranking, rerank), the knowledge graph, ingestion, models, the Week 2 workflows and their tests. Week 2 docs are under `docs/week2/`. The Week 2 repository itself was not modified.

## Architecture

![Agent architecture](docs/week3/images/agent_architecture.png)

**Tools**

| Tool | Type | What it does |
|---|---|---|
| `inspect_service_health` | read-only | Current simulated metrics for a service |
| `search_incident_evidence` | read-only | Week 2 temporal hybrid GraphRAG, using the scenario's current time as the observation cutoff |
| `inspect_deployment_history` | read-only | Deployments and config diffs before now |
| `retrieve_operational_runbook` | read-only | Approved runbooks; runbook notes are quarantined as untrusted |
| `execute_approved_remediation` | **state-changing** | Mutates the simulator only with a matching human approval and an idempotency key |
| `verify_service_recovery` | read-only | Compares post-action metrics with the runbook's thresholds |

**Model versus code.** The model decides the next tool, writes the remediation plan and writes the report narrative. Code handles authorization, argument validation, budgets, retries, idempotency, state mutation, verification thresholds and the terminal status.

**Memory.**
- *Knowledge:* the Pinecone corpus, in its own namespace `chronoiq-week3`.
- *Workflow:* LangGraph checkpoints in `data/agent_state.sqlite`.
- *Operational state, approvals, receipts and the audit trail:* `data/simulator_state.sqlite`.

Everything persists until you delete those files.

**Human approval.** LangGraph `interrupt()` pauses the persisted thread. The Approval Center offers **Approve** (creates an approval bound to the incident, thread, plan version, action and exact parameters), **Reject** (nothing executes) or **Request revision** (invalidates the plan and produces a new version needing fresh approval).

**Error handling.**
- Transient read failures are retried up to 2 times with backoff; permanent failures are never retried, and the agent switches source or escalates.
- If the model fails or returns an invalid decision, a deterministic fallback policy takes over.
- Remediation is never blindly retried, because receipts reconcile the outcome.
- Budgets of 12 tool calls and 3 planning rounds stop runs safely.
- The app has failure-injection controls for demos.

## Setup (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env     # set OPENROUTER_API_KEY and PINECONE_API_KEY
python -m scripts.ingest   # indexes the synthetic corpus into the chronoiq-week3 namespace
streamlit run app.py
```

## Run

```powershell
streamlit run app.py                       # Incident Commander, Knowledge Investigation, History, Evaluation
python -m evaluation.agent_benchmark       # 17-scenario end-to-end benchmark (live models + Pinecone)
pytest -q                                  # offline tests with mocked models
```

## Scenarios

| Scenario | What happens |
|---|---|
| `checkout-pool` | DB pool cut from 100 to 20 → restore to 100 |
| `checkout-pool-retry-storm` | The restore works technically, but the service does not recover → escalate |
| `login-jwks` | Stale JWKS after key rotation → restart api-gateway |
| `inventory-unconfirmed` | Root cause not established → escalate |

Failure injection: a temporary or permanent monitoring failure, evidence search being unavailable, or remediation execution failing.

## Known limitations

- The simulator, its recovery rules and the incidents are synthetic and deterministic. The benchmark shows control flow, governance and resilience, not production reliability.
- Live behaviour depends on the model, and each benchmark scenario is run once.
- Approvals happen in the Streamlit session, with no identity provider or multi-approver workflow.

## License

MIT. See [LICENSE](LICENSE).
