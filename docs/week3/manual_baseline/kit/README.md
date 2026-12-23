# Manual incident kit: Cascading checkout outage after DB pool reduction

Incident INC-001, now = 2026-12-15T10:40:00Z.

Reported symptom: Checkout requests time out; payment backlog, inventory sync delay and gateway errors follow.

Files: `dashboard.json` (current metrics for all 8 services), `deployments.json` (recent changes), `evidence.md` (all tickets, chat, alerts, ADRs and postmortems observable at this time), `runbooks/`.

Topology (A depends on B): api-gateway→auth-service, api-gateway→checkout-service, checkout-service→orders-db, checkout-service→payment-service, checkout-service→inventory-service, checkout-service→order-queue, payment-service→payflow-gateway, payment-service→order-queue, payment-service→orders-db, order-queue→payment-service, inventory-service→orders-db.
