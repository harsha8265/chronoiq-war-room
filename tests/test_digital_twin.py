"""Digital twin: topology, propagation, snapshots, isolated what-if simulation, ranking, governance (no network)."""
import networkx as nx
import pytest

from digital_twin import engine
from digital_twin.simulation import Strategy, impact_analysis, simulate, state_hash, take_snapshot
from digital_twin.topology import build_topology, dependents, validate_topology
from incident_commander import policy
from incident_commander import tools as T
from incident_commander import war_room_tools as WT
from incident_commander.simulator import Simulator
from strategies import ranking

RESTORE = Strategy(strategy_id="S-restore", name="Restore pool", action_type="restore_config",
                   params={"service": "checkout-service", "property": "db.pool.max_size", "value": 100}, runbook_id="RB-001")
RESTART_CO = Strategy(strategy_id="S-restart-co", name="Restart checkout", action_type="restart_service",
                      params={"service": "checkout-service"}, runbook_id="RB-005")
RESTART_DB = Strategy(strategy_id="S-restart-db", name="Restart orders-db", action_type="restart_service",
                      params={"service": "orders-db"}, runbook_id="RB-005")
ROLLBACK = Strategy(strategy_id="S-rollback", name="Roll back v2.4.1", action_type="rollback_deployment",
                    params={"service": "checkout-service", "target_version": "v2.4.0"}, runbook_id="RB-002")


@pytest.fixture
def twin(tmp_path):
    sim = Simulator(tmp_path / "sim.sqlite")
    key = sim.reset_scenario("checkout-pool")
    ctx = T.Ctx(incident_key=key, thread_id="thread-1", now="2026-12-15T10:40:00Z")
    return sim, key, ctx


def live_version(sim, key):
    st = sim.state(key)
    return state_hash(st["config"], st["conditions"])


# --------------------------------------------------------------------------- topology + propagation
def test_topology_valid_direction_and_cycle():
    g = build_topology()
    assert validate_topology(g) == []
    assert g.has_edge("checkout-service", "orders-db")            # checkout depends on orders-db
    assert "checkout-service" in dependents(g, "orders-db")        # so orders-db failures can reach checkout
    assert "orders-db" not in dependents(g, "checkout-service")    # but not the other way round
    assert not nx.is_directed_acyclic_graph(g)                     # deliberate payment <-> queue cycle


def test_cascading_propagation_respects_rules_not_just_edges(twin):
    sim, key, _ = twin
    h = sim.state(key)["health"]
    assert h["checkout-service"]["status"] == "critical" and h["checkout-service"]["error_rate"] == 0.31
    assert {s for s in h if h[s]["status"] != "healthy"} == {"orders-db", "checkout-service", "payment-service",
                                                            "order-queue", "inventory-service", "api-gateway"}
    assert h["auth-service"]["status"] == "healthy"                # connected to the gateway, but unaffected
    imp = impact_analysis(h)
    assert imp["probable_origins"] == ["orders-db"] and "api-gateway" in imp["indirectly_affected"]


def test_cycle_converges_with_bounded_iterations():
    cfg = {"checkout-service": {"db.pool.max_size": 100}, "payment-service": {"processor": "primary"}}
    h = engine.compute_health(cfg, {"payflow_outage": True})
    assert h["order-queue"]["status"] == "critical" and h["payment-service"]["status"] == "critical"


# --------------------------------------------------------------------------- snapshots + isolation (MANDATORY)
def test_mandatory_simulation_isolation_and_order_independence(twin):
    sim, key, _ = twin
    v0, state0 = live_version(sim, key), sim.state(key)
    snap = take_snapshot(key, state0)
    a1, b1 = simulate(snap, RESTORE), simulate(snap, RESTART_DB)
    assert a1.baseline_version == b1.baseline_version == snap.infra_version == v0   # same baseline input
    assert live_version(sim, key) == v0 and sim.state(key) == state0               # no active-state mutation
    b2, a2 = simulate(snap, RESTART_DB), simulate(snap, RESTORE)                     # reverse order
    assert a1.model_dump(exclude={"duration_ms"}) == a2.model_dump(exclude={"duration_ms"})
    assert b1.model_dump(exclude={"duration_ms"}) == b2.model_dump(exclude={"duration_ms"})
    with pytest.raises(Exception):
        snap.config = {}                                                            # snapshots are frozen


def test_simulation_tool_isolated_and_deterministic(twin):
    sim, key, ctx = twin
    snap = WT.snapshot_active(sim, key)
    r1 = WT.simulate_remediation_strategy(ctx, RESTORE, snap, sim=sim)
    r2 = WT.simulate_remediation_strategy(ctx, RESTORE, snap, sim=sim)
    assert r1.ok and r1.data["simulation_id"] == r2.data["simulation_id"]
    assert r1.data["projected_recovered"] == r2.data["projected_recovered"]
    assert sim.state(key)["config"]["checkout-service"]["db.pool.max_size"] == 20 and sim.receipts() == []


def test_what_if_outcomes_differ_by_strategy(twin):
    sim, key, _ = twin
    snap = take_snapshot(key, sim.state(key))
    restore, restart_co, restart_db, rollback = (simulate(snap, s) for s in (RESTORE, RESTART_CO, RESTART_DB, ROLLBACK))
    assert restore.recovery_ratio == 1.0 and restore.recovery_steps == 1 and restore.critical_restored
    assert restart_co.remaining_degraded and restart_co.recovery_steps is None          # restart does not fix config
    assert restart_db.disruption_service_steps > restart_co.disruption_service_steps     # DB restart disrupts more
    assert len(restart_db.blast_radius) > len(restore.blast_radius)
    assert rollback.remaining_degraded                                                  # pool still 20 after rollback


def test_recovery_ratio_denominator_is_affected_services(twin):
    sim, key, _ = twin
    snap = take_snapshot(key, sim.state(key))
    r = simulate(snap, RESTORE)
    assert r.recovery_ratio == round(len(r.projected_recovered) / len(r.affected_at_baseline), 3)


def test_failed_simulation_reported_not_fabricated(twin):
    sim, key, _ = twin
    snap = take_snapshot(key, sim.state(key))
    bad = Strategy(strategy_id="S-bad", name="x", action_type="delete_everything", params={"service": "orders-db"},
                   runbook_id="RB-001")
    r = simulate(snap, bad)
    assert r.status == "failed" and r.error and not r.projected_metrics


# --------------------------------------------------------------------------- ranking
def test_ranking_prefers_restore_and_rejects_ineligible(twin):
    sim, key, _ = twin
    snap = take_snapshot(key, sim.state(key))
    deps = sim.state(key)["deployments"]
    rbs = list(T.load_runbooks().values())
    cands = [RESTORE, RESTART_CO, RESTART_DB, ROLLBACK,
             Strategy(strategy_id="S-bad", name="pool 5000", action_type="restore_config",
                      params={"service": "checkout-service", "property": "db.pool.max_size", "value": 5000}, runbook_id="RB-001")]
    rows = []
    for c in cands:
        v = ranking.validate_strategy(c, rbs, deps, snap)
        rows.append({**c.model_dump(), "eligible": not v, "violations": v})
    sims = {c.strategy_id: simulate(snap, c).model_dump() for c in cands if c.strategy_id != "S-bad"}
    out = ranking.rank(rows, sims)
    assert out["recommended"] == "S-restore"
    assert next(r for r in out["rows"] if r["strategy_id"] == "S-bad")["status"] == "rejected"
    assert [r["strategy_id"] for r in sorted([r for r in out["rows"] if r["rank"]], key=lambda r: r["rank"])][0] == "S-restore"


def test_no_recommendation_when_nothing_helps(tmp_path):
    sim = Simulator(tmp_path / "s.sqlite")
    key = sim.reset_scenario("inventory-unconfirmed")
    snap = take_snapshot(key, sim.state(key))
    st = Strategy(strategy_id="S-r", name="restart inventory", action_type="restart_service",
                  params={"service": "inventory-service"}, runbook_id="RB-005")
    out = ranking.rank([{**st.model_dump(), "eligible": True, "violations": []}], {"S-r": simulate(snap, st).model_dump()})
    assert out["recommended"] is None


# --------------------------------------------------------------------------- governance (MANDATORY stale approval)
def test_mandatory_stale_approval_blocked(twin):
    sim, key, ctx = twin
    snap = WT.snapshot_active(sim, key)
    apr = policy.grant_approval(sim, incident_key=key, thread_id="thread-1", plan_version=1, action_type="restore_config",
                                params=RESTORE.params, approver="t", strategy_id="S-restore", infra_version=snap.infra_version)
    sim.external_change(key, "checkout-service", "db.pool.max_size", 40)     # infrastructure changed after approval
    r = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE.params, "RB-001", sim=sim, strategy_id="S-restore")
    assert not r.ok and r.error_category == "stale_state" and sim.receipts() == []
    assert sim.state(key)["config"]["checkout-service"]["db.pool.max_size"] == 40   # untouched by the agent
    fresh = WT.snapshot_active(sim, key)                                             # revalidate + fresh approval
    apr2 = policy.grant_approval(sim, incident_key=key, thread_id="thread-1", plan_version=2, action_type="restore_config",
                                 params=RESTORE.params, approver="t", strategy_id="S-restore", infra_version=fresh.infra_version)
    r2 = T.execute_approved_remediation(ctx, apr2, 2, "restore_config", RESTORE.params, "RB-001", sim=sim, strategy_id="S-restore")
    assert r2.ok and r2.data["status"] == "executed"


def test_strategy_binding_enforced(twin):
    sim, key, ctx = twin
    snap = WT.snapshot_active(sim, key)
    apr = policy.grant_approval(sim, incident_key=key, thread_id="thread-1", plan_version=1, action_type="restore_config",
                                params=RESTORE.params, approver="t", strategy_id="S-restore", infra_version=snap.infra_version)
    r = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE.params, "RB-001", sim=sim, strategy_id="S-other")
    assert not r.ok and r.error_category == "unauthorized"


# --------------------------------------------------------------------------- multi-service verification (MANDATORY partial)
def test_mandatory_partial_recovery_not_resolved(tmp_path):
    sim = Simulator(tmp_path / "s.sqlite")
    key = sim.reset_scenario("checkout-pool-retry-storm")
    ctx = T.Ctx(incident_key=key, thread_id="t", now="2026-12-15T10:40:00Z")
    baseline = sim.state(key)["baseline_unhealthy"]
    snap = WT.snapshot_active(sim, key)
    apr = policy.grant_approval(sim, incident_key=key, thread_id="t", plan_version=1, action_type="restore_config",
                                params=RESTORE.params, approver="t", strategy_id="S-restore", infra_version=snap.infra_version)
    assert T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE.params, "RB-001", sim=sim,
                                          strategy_id="S-restore").ok
    v = WT.verify_service_recovery(ctx, "RB-001", baseline, sim=sim)
    assert v.ok and not v.data["verified"] and v.data["outcome"] == "partial"
    assert "orders-db" in v.data["recovered_services"] and "checkout-service" in v.data["remaining_unhealthy"]


def test_full_multi_service_recovery_and_projection_agreement(twin):
    sim, key, ctx = twin
    baseline = sim.state(key)["baseline_unhealthy"]
    snap = WT.snapshot_active(sim, key)
    proj = simulate(snap, RESTORE)
    apr = policy.grant_approval(sim, incident_key=key, thread_id="thread-1", plan_version=1, action_type="restore_config",
                                params=RESTORE.params, approver="t", strategy_id="S-restore", infra_version=snap.infra_version)
    T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE.params, "RB-001", sim=sim, strategy_id="S-restore")
    v = WT.verify_service_recovery(ctx, "RB-001", baseline, proj.projected_metrics, sim=sim)
    assert v.data["verified"] and v.data["outcome"] == "recovered" and v.data["projection_agreement"] is True
    assert set(v.data["recovered_services"]) == set(baseline)


def test_external_dependency_reported_outside_control(tmp_path):
    sim = Simulator(tmp_path / "s.sqlite")
    key = sim.reset_scenario("payment-outage")
    ctx = T.Ctx(incident_key=key, thread_id="t", now="2026-12-19T16:05:00Z")
    baseline = sim.state(key)["baseline_unhealthy"]
    params = {"service": "payment-service", "processor": "backup"}
    snap = WT.snapshot_active(sim, key)
    apr = policy.grant_approval(sim, incident_key=key, thread_id="t", plan_version=1, action_type="failover_payment_processor",
                                params=params, approver="t", infra_version=snap.infra_version)
    assert T.execute_approved_remediation(ctx, apr, 1, "failover_payment_processor", params, "RB-004", sim=sim).ok
    v = WT.verify_service_recovery(ctx, "RB-004", baseline, sim=sim)
    assert v.data["verified"] and v.data["external_outside_control"] == ["payflow-gateway"]


def test_inspect_infrastructure_tool(twin):
    sim, key, ctx = twin
    r = WT.inspect_infrastructure(ctx, sim=sim)
    assert r.ok and r.data["counts"]["critical"] == 1 and r.data["impact"]["probable_origins"] == ["orders-db"]
    assert any(d["deployment_id"] == "CFG-9931" for d in r.data["deployments"])
