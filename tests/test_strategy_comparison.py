"""Strategy comparison is meaningful: deterministic twin + ranking only (no models, no network).

Each case below is a property of the simulated outcomes, asserted directly, not a hand-written expected answer."""
import copy

import pytest

from digital_twin import engine
from digital_twin.simulation import Strategy, simulate, take_snapshot
from incident_commander.simulator import SCENARIOS
from incident_commander.tools import load_runbooks
from strategies import ranking

C = dict
CANDS = {
    "restore_pool": ("RB-001", "restore_config", C(service="checkout-service", property="db.pool.max_size", value=100)),
    "restart_checkout": ("RB-005", "restart_service", C(service="checkout-service")),
    "restart_db": ("RB-005", "restart_service", C(service="orders-db")),
    "rollback": ("RB-002", "rollback_deployment", C(service="checkout-service", target_version="v2.4.0")),
    "restart_gateway": ("RB-003", "restart_service", C(service="api-gateway")),
    "revert_kid": ("RB-006", "restore_config", C(service="auth-service", property="jwt.signing_kid", value="k-2026-11")),
    "restart_inventory": ("RB-005", "restart_service", C(service="inventory-service")),
    "failover": ("RB-004", "failover_payment_processor", C(service="payment-service", processor="backup")),
}


def arena(scenario: str, names: list[str]) -> tuple[dict, dict]:
    sc = copy.deepcopy(SCENARIOS[scenario])
    sc["health"] = engine.compute_health(sc["config"], sc["conditions"])
    snap = take_snapshot("k", sc)
    runbooks = list(load_runbooks().values())
    strategies, sims = [], {}
    for n in names:
        rb, a, p = CANDS[n]
        st = Strategy(strategy_id=n, name=n, action_type=a, params=p, runbook_id=rb)
        v = ranking.validate_strategy(st, runbooks, sc["deployments"], snap)
        strategies.append({**st.model_dump(), "eligible": not v, "violations": v})
        if not v:
            sims[n] = simulate(snap, st).model_dump()
    return ranking.rank(strategies, sims), sims


def test_obvious_remediation_is_ineffective():
    """Restarting the failing service is the 'obvious' fix for a checkout outage; the twin shows it recovers nothing."""
    comp, sims = arena("checkout-pool", ["restart_checkout", "restore_pool"])
    assert sims["restart_checkout"]["projected_recovered"] == []
    assert comp["recommended"] == "restore_pool"
    assert "recovers 0/6" in comp["explanations"]["restart_checkout"]


def test_comparable_recovery_broken_by_secondary_objectives():
    """Both fixes fully recover the login incident; the ranking falls through to time-to-recovery, not recovery %."""
    comp, sims = arena("login-jwks", ["restart_gateway", "revert_kid"])
    a, b = sims["restart_gateway"], sims["revert_kid"]
    assert a["projected_recovered"] == b["projected_recovered"] == ["api-gateway"]       # comparable recovery
    assert b["recovery_steps"] < a["recovery_steps"]
    assert comp["recommended"] == "revert_kid"
    assert any("recovery steps" in t for t in comp["tradeoffs"])


def test_strategies_differ_in_disruption_and_secondary_failures():
    comp, sims = arena("checkout-pool", ["restore_pool", "restart_checkout", "restart_db", "restart_inventory"])
    d = {k: v["disruption_service_steps"] for k, v in sims.items()}
    assert d["restore_pool"] == 0 < d["restart_checkout"] < d["restart_db"]
    assert "orders-db" in sims["restart_db"]["newly_disrupted"]
    assert "secondary disruption" in comp["explanations"]["restart_db"]
    ranks = {r["strategy_id"]: r["rank"] for r in comp["rows"]}
    assert ranks["restart_checkout"] < ranks["restart_db"]       # equal recovery (0), less disruption ranks higher


def test_no_safe_effective_remediation():
    comp, sims = arena("inventory-unconfirmed", ["restart_inventory", "restart_checkout"])
    assert all(not v["projected_recovered"] for v in sims.values())
    assert comp["recommended"] is None and comp["no_effective_reason"]


def test_ranking_is_multi_objective_not_recovery_percentage():
    assert ranking.DEFAULT_CRITERIA == ["critical_restored", "remaining_unhealthy", "disruption", "recovery_steps",
                                        "blast_radius"]
    assert "recovery_ratio" not in ranking.DEFAULT_CRITERIA


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_explanations_cover_every_strategy(scenario):
    comp, _ = arena(scenario, list(CANDS))
    assert set(comp["explanations"]) == {r["strategy_id"] for r in comp["rows"]}
