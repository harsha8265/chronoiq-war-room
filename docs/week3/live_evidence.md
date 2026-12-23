# Live end-to-end evidence: restart, changing environment, partial recovery

**What this is.** One live War Room incident (`WR-bf0affe557`) run by
`python -m scripts.live_restart_drift_demo`, which runs each phase in a **separate operating-system process**, so the
workflow must be rebuilt from SQLite every time (this is not a Streamlit rerun).
- **Live calls:** real OpenRouter inference and real Pinecone retrieval (namespace `chronoiq-week3`).
- **Models:** strategist/report/evidence: `anthropic/claude-sonnet-5.5`, commander/critic: `anthropic/claude-haiku-5.5`.
- **Infrastructure:** the local simulated digital twin. No real infrastructure exists.
- **Source of every value below:** `docs/week3/evidence/live_phase{1,2,3}.json`, written by that run and rendered by
  `scripts/render_live_evidence.py`.

**Disclosure.** The first attempt at this run crashed *after* phase 1, in my own summary code (a wrong field name,
`duration_ms` instead of `duration_s`). That attempt left one paused incident in the local database. I fixed the script and
re-ran all three phases from the start; the run below is the complete second attempt.

## Phase 1: investigate, simulate, pause (process 47064, 43.5 s wall time)
- **Status:** `awaiting_approval`, plan v1, snapshot `SNAP-15df61d8` at infrastructure version `v-00de321d7b35`.
- **Agents that reported:** impact, investigator, sre.
- **Evidence:** 10 items, observation cutoff 2026-12-15T10:40:00Z.
- **Model usage:** 4 calls, 11034 input / 4165 output tokens. Agent time 43.4 s.

| Strategy | Action | Params | Eligible | Simulated recovery | Ranking explanation (from simulation) |
|---|---|---|---|---|---|
| S1.1 Restore checkout-service db.pool.max_size to 100 | `restore_config` | `{"service": "checkout-service", "property": "db.pool.max_size", "value": 100}` | True | 6/6 | Rank 1: recovers 6/6 affected services by step 1; 0 internal service(s) still unhealthy; 0 service-step(s) of self-inflicted disruption; blast radius 2. |
| S1.2 Roll back checkout-service to v2.4.0 | `rollback_deployment` | `{"service": "checkout-service", "target_version": "v2.4.0"}` | True | 0/6 | Rank 2: recovers 0/6 affected services; 6 internal service(s) still unhealthy (api-gateway, checkout-service, inventory-service, order-queue, orders-db, payment-service); 1 service-step(s) of self-inflicted disruption; blast radius 2; causes secondary disruption of api-gateway; does not restore every critical service. |
| S1.3 Restart checkout-service | `restart_service` | `{"service": "checkout-service"}` | True | 0/6 | Rank 3: recovers 0/6 affected services; 6 internal service(s) still unhealthy (api-gateway, checkout-service, inventory-service, order-queue, orders-db, payment-service); 1 service-step(s) of self-inflicted disruption; blast radius 2; causes secondary disruption of api-gateway; does not restore every critical service. |

**Recommended:** S1.1. **Receipts written:** 0 (nothing executed before approval).

**Tool calls:**
1. `investigator:search_incident_evidence attempt 1 ok=True 17098ms · 10 evidence items`
2. `sre:inspect_infrastructure attempt 1 ok=True 9ms · {'healthy': 2, 'degraded': 5, 'critical': 1}`
3. `strategist:retrieve_operational_runbook attempt 1 ok=True 16ms · RB-001, RB-005, RB-004, RB-002`
4. `strategist:simulate_remediation_strategy attempt 1 ok=True 6ms · recovered 6/6, remaining []`
5. `strategist:simulate_remediation_strategy attempt 1 ok=True 6ms · recovered 0/6, remaining ['api-gateway', 'checkout-service', 'inventory-service', 'order-queue', 'orders-db', `
6. `strategist:simulate_remediation_strategy attempt 1 ok=True 7ms · recovered 0/6, remaining ['api-gateway', 'checkout-service', 'inventory-service', 'order-queue', 'orders-db', `

## Phase 2: restart, new failure during approval, stale refusal, reassessment (process 69580, 28.9 s)
**Rebuilt from SQLite in a fresh process:**
`{"thread_id": "WR-bf0affe557", "evidence": true, "findings": true, "snapshot": true, "simulations": true, "strategies": true, "tool_history": true, "pending_approval": true, "receipts_so_far": 0}`

**Then:** payflow_outage=True while approval pending (plan simulated on v-00de321d7b35). The operator approved the old recommendation, **S1.1**.

**Outcome:**
- **Execution refused:** the `execute_approved_remediation` call failed with `stale_state`, so nothing changed (receipts: 0).
- **Approval marked stale:** `{"approval_id": "APR-5cbc80ad5c", "strategy_id": "S1.1", "infra_version": "v-00de321d7b35"}`.
- **Reassessment:**
  - version `v-00de321d7b35` → `v-616e452f86a0`
  - changes: ['condition.payflow_outage: None -> True']
  - newly unhealthy: ['payflow-gateway']
  - probable origins now: ['orders-db', 'payflow-gateway']
- **Previous plan kept as stale history:** `[{"plan_version": 1, "snapshot_id": "SNAP-15df61d8", "infra_version": "v-00de321d7b35"}]`.
- **Revised strategies:** plan v2, freshly simulated on snapshot `SNAP-9ce6451b`, then paused for a **fresh approval**:

| Strategy | Action | Params | Eligible | Simulated recovery | Ranking explanation (from simulation) |
|---|---|---|---|---|---|
| S2.1 Restore checkout-service DB pool size to 100 | `restore_config` | `{"service": "checkout-service", "property": "db.pool.max_size", "value": 100}` | True | 2/7 | Rank 1: recovers 2/7 affected services; 4 internal service(s) still unhealthy (api-gateway, checkout-service, order-queue, payment-service); 0 service-step(s) of self-inflicted disruption; blast radius 2; does not restore every critical service. |
| S2.2 Fail over payment-service to the backup processor | `failover_payment_processor` | `{"service": "payment-service", "processor": "backup"}` | True | 0/7 | Rank 3: recovers 0/7 affected services; 6 internal service(s) still unhealthy (api-gateway, checkout-service, inventory-service, order-queue, orders-db, payment-service); 0 service-step(s) of self-inflicted disruption; blast radius 4; does not restore every critical service. |
| S2.3 Roll back checkout-service code to v2.4.0 | `rollback_deployment` | `{"service": "checkout-service", "target_version": "v2.4.0"}` | True | 0/7 | Rank 2: recovers 0/7 affected services; 6 internal service(s) still unhealthy (api-gateway, checkout-service, inventory-service, order-queue, orders-db, payment-service); 0 service-step(s) of self-inflicted disruption; blast radius 2; does not restore every critical service. |

**Tool calls in this phase** (after the 6 from phase 1):
7. `commander:execute_approved_remediation attempt 1 ok=False 5ms · stale_state: infrastructure changed since approval (approved v-00de321d7b35, now v-616e452f86a0): re-simulate `
8. `sre:inspect_infrastructure attempt 1 ok=True 6ms · {'healthy': 1, 'degraded': 2, 'critical': 5}`
9. `strategist:retrieve_operational_runbook attempt 1 ok=True 14ms · RB-001, RB-005, RB-004, RB-002`
10. `strategist:simulate_remediation_strategy attempt 1 ok=True 5ms · recovered 2/7, remaining ['api-gateway', 'checkout-service', 'order-queue', 'payflow-gateway', 'payment-servic`
11. `strategist:simulate_remediation_strategy attempt 1 ok=True 6ms · recovered 0/7, remaining ['api-gateway', 'checkout-service', 'inventory-service', 'order-queue', 'orders-db', `
12. `strategist:simulate_remediation_strategy attempt 1 ok=True 7ms · recovered 0/7, remaining ['api-gateway', 'checkout-service', 'inventory-service', 'order-queue', 'orders-db', `

## Phase 3: fresh approval, execution, independent verification (process 53884, 12.1 s)
- **Approved:** S2.1 (plan v2, infrastructure `v-616e452f86a0`).
- **Receipt:** `{"action_id": "ACT-6ecd958d9a", "status": "executed", "duplicate": false, "request_id": "REQ-684e6976", "approval_id": "APR-eafcec0e0a", "strategy_id": "S2.1"}`.
- **Verification:**
  - outcome **partial**
  - recovered ['inventory-service', 'orders-db']
  - still unhealthy ['api-gateway', 'checkout-service', 'order-queue', 'payment-service']
  - outside our control ['payflow-gateway']
  - projection matched sandbox: True
- **Unresolved problems identified by the recovery agent:**
  - checkout-service error_rate=0.184 (needs <= 0.01)
  - checkout-service p95_latency_ms=2500 (needs <= 1000)
  - checkout-service status=degraded (needs == healthy)
  - api-gateway status=degraded (needs == healthy)
  - order-queue status=critical (needs == healthy)
  - payment-service status=critical (needs == healthy)
- **Terminal status:** `partially_recovered` (not reported as resolved).
- **Totals:** 7 model calls; agent time 84.3 s (excludes approval wait 5.9 s).

## What this does and does not show
- **Shown:** the workflow survives a real process restart; a change in the environment invalidates a granted
  approval at the execution boundary; the agent reassesses and revises its strategies instead of executing the outdated plan;
  verification reports partial recovery honestly.
- **Not shown:**
  - Agreement between projection and sandbox is expected, because both use the same rule engine. It checks
    workflow consistency, not how a real system would behave.
  - In the twin, failing over payments alone recovers nothing while the database is still saturated. With two
    faults active, no single allowlisted action recovers everything; a second remediation would need its own
    approval cycle.
