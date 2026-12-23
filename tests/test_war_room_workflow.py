"""War Room LangGraph workflow with mocked models and mocked evidence search (no network)."""
import pytest

import incident_commander.war_room as WR
from incident_commander import tools as T
from incident_commander.simulator import get_simulator
from tests.test_incident_commander import fake_evidence

OBJ = ("Investigate this production incident, identify affected services, compare remediation strategies and recommend "
       "the safest effective resolution. Request my approval before making changes.")
CASCADE = [dict(name="Restore DB pool", runbook_id="RB-001", action_type="restore_config", target_service="checkout-service",
                config_property="db.pool.max_size", config_value=100, supporting_evidence=["CFG-9931"]),
           dict(name="Restart checkout", runbook_id="RB-005", action_type="restart_service", target_service="checkout-service"),
           dict(name="Restart orders-db", runbook_id="RB-005", action_type="restart_service", target_service="orders-db"),
           dict(name="Roll back v2.4.1", runbook_id="RB-002", action_type="rollback_deployment",
                target_service="checkout-service", target_version="v2.4.0")]
PAYMENT = [dict(name="Fail over processor", runbook_id="RB-004", action_type="failover_payment_processor",
                target_service="payment-service", processor="backup"),
           dict(name="Restart payment", runbook_id="RB-005", action_type="restart_service", target_service="payment-service")]


class FakeLLM:
    def __init__(self, strategies=CASCADE, feasible=True):
        self.strategies, self.feasible, self.calls = strategies, feasible, []

    def __call__(self, schema, role, user, usage=None, fast=False):
        self.calls.append(role)
        if role == "wr_commander":
            raise RuntimeError("model unavailable")          # deterministic fallback drives delegation
        if role == "wr_strategist":
            return schema(feasible=self.feasible, insufficient_reason="cause not established",
                          leading_hypothesis="pool reduced to 20", strategies=self.strategies if self.feasible else [])
        if role == "wr_critic":
            return schema(summary="ranking is sound", agrees_with_ranking=True)
        return schema(summary="summary", conclusion="conclusion")


@pytest.fixture
def wr(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_CHECKPOINT_DB", str(tmp_path / "agent.sqlite"))
    monkeypatch.setenv("INCIDENT_SIMULATOR_DB", str(tmp_path / "sim.sqlite"))
    monkeypatch.setenv("AGENT_RETRY_BACKOFF_S", "0")
    monkeypatch.setattr(T, "_evidence", fake_evidence)
    llm = FakeLLM()
    monkeypatch.setattr(WR, "structured", llm)
    WR._GRAPHS.clear()
    return llm


def pool(s):
    return get_simulator().state(s["incident_key"])["config"]["checkout-service"]["db.pool.max_size"]


def test_mandatory_end_to_end_cascade(wr):
    s = WR.start("checkout-pool", OBJ)
    assert set(s["findings"]) == {"investigator", "sre", "impact"}                 # agents delegated, all reported
    assert s["impact"]["probable_origins"] == ["orders-db"]
    assert len([x for x in s["strategies"] if x["eligible"]]) == 4 and len(s["simulations"]) == 4
    assert s["comparison"]["recommended"] == "S1.1" and s["awaiting_approval"]
    assert pool(s) == 20 and get_simulator().receipts() == []                       # nothing executed before approval
    s = WR.resume(s["thread_id"], "approve", "S1.1", "sre-lead")
    assert s["receipt"]["status"] == "executed" and pool(s) == 100
    v = s["verification"]
    assert s["status"] == "resolved" and v["outcome"] == "recovered" and v["projection_agreement"] is True
    assert set(v["recovered_services"]) == {"orders-db", "checkout-service", "payment-service", "order-queue",
                                            "inventory-service", "api-gateway"}


def test_human_selects_alternative_strategy(wr):
    s = WR.start("checkout-pool", OBJ)
    s = WR.resume(s["thread_id"], "approve", "S1.2", "sre-lead")                    # restart checkout instead
    assert s["approval"]["overrode_recommendation"] and s["receipt"]["strategy_id"] == "S1.2"
    assert s["status"] == "escalated" and s["verification"]["outcome"] == "not_recovered" and pool(s) == 20


def test_ineligible_strategy_cannot_be_selected(wr):
    wr.strategies = [dict(name="Huge pool", runbook_id="RB-001", action_type="restore_config",
                          target_service="checkout-service", config_property="db.pool.max_size", config_value=5000)] + CASCADE[:3]
    s = WR.start("checkout-pool", OBJ)
    bad = next(x for x in s["strategies"] if not x["eligible"])
    with pytest.raises(Exception):
        WR.resume(s["thread_id"], "approve", bad["strategy_id"])
    assert get_simulator().receipts() == []


def test_mandatory_stale_state_reassesses_revises_and_requires_fresh_approval(wr):
    s = WR.start("checkout-pool", OBJ)
    v1 = s["snapshot"]["infra_version"]
    get_simulator().external_change(s["incident_key"], "checkout-service", "db.pool.max_size", 40)   # after simulation
    s = WR.resume(s["thread_id"], "approve", "S1.1")
    assert s["awaiting_approval"] and s["snapshot"]["infra_version"] != v1 and get_simulator().receipts() == []
    assert s["approval"]["status"] == "stale" and s["plan_version"] == 2
    ra = s["reassessments"][-1]
    assert ra["from_infra_version"] == v1 and "config.checkout-service.db.pool.max_size: 20 -> 40" in ra["changes"]
    assert s["stale_simulations"][-1]["plan_version"] == 1 and s["interrupt"]["infra_version"] == s["snapshot"]["infra_version"]
    with pytest.raises(ValueError):                       # the stale strategy id cannot be approved any more
        WR.resume(s["thread_id"], "approve", "S1.1")
    s = WR.resume(s["thread_id"], "approve", "S2.1")
    assert s["status"] == "resolved" and pool(s) == 100


class ChangingLLM(FakeLLM):
    """Strategist proposes payment strategies only once it is told about the new outage (via the revision note)."""
    def __call__(self, schema, role, user, usage=None, fast=False):
        if role == "wr_strategist" and "payflow_outage" in user:
            self.calls.append(role)
            return schema(feasible=True, leading_hypothesis="pool reduced AND PayFlow outage",
                          strategies=PAYMENT + CASCADE[:1])
        return super().__call__(schema, role, user, usage, fast)


def test_new_failure_during_approval_is_not_executed_on_stale_plan(wr, monkeypatch):
    llm = ChangingLLM()
    monkeypatch.setattr(WR, "structured", llm)
    s = WR.start("checkout-pool", OBJ)
    assert {x["action_type"] for x in s["strategies"]} == {"restore_config", "restart_service", "rollback_deployment"}
    get_simulator().external_condition(s["incident_key"], "payflow_outage", True)   # new payment failure mid-approval
    s = WR.resume(s["thread_id"], "approve", "S1.1")
    assert get_simulator().receipts() == [] and s["awaiting_approval"] and pool(s) == 20
    ra = s["reassessments"][-1]
    assert "condition.payflow_outage: None -> True" in ra["changes"] and "payflow-gateway" in ra["newly_unhealthy"]
    fail = next(x for x in s["strategies"] if x["action_type"] == "failover_payment_processor")
    assert fail["eligible"] and fail["strategy_id"] in s["simulations"]          # revised and freshly simulated
    s = WR.resume(s["thread_id"], "approve", s["comparison"]["recommended"])
    assert s["status"] in ("partially_recovered", "escalated") and s["verification"]["remaining_unhealthy"]


def test_mandatory_partial_recovery(wr):
    s = WR.start("checkout-pool-retry-storm", OBJ)
    s = WR.resume(s["thread_id"], "approve", s["comparison"]["recommended"])
    assert s["status"] == "partially_recovered" and "checkout-service" in s["verification"]["remaining_unhealthy"]


def test_mandatory_restart_and_resume(wr):
    s = WR.start("checkout-pool", OBJ)
    tid, strategies, snap = s["thread_id"], s["strategies"], s["snapshot"]
    WR._GRAPHS.clear()                                                                 # application restart
    r = WR.snapshot(tid)
    assert r["awaiting_approval"] and r["strategies"] == strategies and r["snapshot"] == snap and r["evidence"]
    assert WR.resume(tid, "approve", "S1.1")["status"] == "resolved"


def test_rejection_and_revision(wr):
    s = WR.start("checkout-pool", OBJ)
    s = WR.resume(s["thread_id"], "revise", comment="exclude restarts")
    assert s["awaiting_approval"] and s["plan_version"] == 2 and s["strategies"][0]["strategy_id"] == "S2.1"
    s = WR.resume(s["thread_id"], "reject", comment="change freeze")
    assert s["status"] == "rejected" and pool(s) == 20 and get_simulator().receipts() == []


def test_payment_outage_uses_different_strategy(wr):
    wr.strategies = PAYMENT
    s = WR.start("payment-outage", OBJ)
    assert s["impact"]["probable_origins"] == ["payflow-gateway"] and s["comparison"]["recommended"] == "S1.1"
    s = WR.resume(s["thread_id"], "approve", "S1.1")
    assert s["status"] == "resolved" and s["verification"]["external_outside_control"] == ["payflow-gateway"]


def test_transient_simulation_failure_retried(wr):
    s = WR.start("checkout-pool", OBJ, failures={"simulate_remediation_strategy": {"mode": "transient", "count": 1}})
    assert s["awaiting_approval"] and all(v["status"] == "completed" for v in s["simulations"].values())
    assert s["retries"] >= 1


def test_persistent_infrastructure_failure_escalates(wr):
    s = WR.start("checkout-pool", OBJ, failures={"inspect_infrastructure": {"mode": "permanent"}})
    assert s["status"] == "escalated" and "inspect_infrastructure" in s["failed_tools"] and not s.get("strategies")


def test_insufficient_evidence_escalates(wr):
    wr.feasible = False
    s = WR.start("inventory-unconfirmed", OBJ)
    assert s["status"] == "escalated" and "insufficient evidence" in s["escalation_reason"]


def test_conflict_detected_between_agents(wr, monkeypatch):
    def misleading(sim, ctx, question):
        d, refs = fake_evidence(sim, ctx, question)
        d["hypotheses"][0]["statement"] = "The PayFlow payment gateway is down"
        return d, refs
    monkeypatch.setattr(T, "_evidence", misleading)
    s = WR.start("checkout-pool", OBJ)
    assert any("payflow-gateway" in c for c in s["conflicts"])


def test_simulations_never_mutate_active_state(wr):
    s = WR.start("checkout-pool", OBJ)
    st = get_simulator().state(s["incident_key"])
    assert st["applied_actions"] == [] and st["config"]["checkout-service"]["db.pool.max_size"] == 20


def test_investigation_rounds_bounded_then_plans(wr, monkeypatch):
    def always_delegate(schema, role, user, usage=None, fast=False):
        if role == "wr_commander":
            return schema(action="delegate", assignments=[{"agent": "investigator", "question": "more?"}, {"agent": "sre"}], rationale="again")
        return FakeLLM()(schema, role, user)
    monkeypatch.setattr(WR, "structured", always_delegate)
    monkeypatch.setenv("AGENT_MAX_INVESTIGATION_ROUNDS", "2")
    s = WR.start("checkout-pool", OBJ)
    assert any(d["source"] == "policy" and d["action"] == "plan_strategies" for d in s["decisions"])
    assert s["awaiting_approval"] and s["rounds"] == 2
