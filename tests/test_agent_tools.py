"""Simulator, policy and tool contracts (no network)."""
import pytest

from incident_commander import policy
from incident_commander import tools as T
from incident_commander.simulator import Simulator

RESTORE = {"service": "checkout-service", "property": "db.pool.max_size", "value": 100}


@pytest.fixture
def env(tmp_path):
    sim = Simulator(tmp_path / "sim.sqlite")
    key = sim.reset_scenario("checkout-pool")
    ctx = T.Ctx(incident_key=key, thread_id="thread-1", now="2026-12-15T10:40:00Z")
    return sim, key, ctx


def approve(sim, key, thread="thread-1", version=1, params=RESTORE, action="restore_config"):
    return policy.grant_approval(sim, incident_key=key, thread_id=thread, plan_version=version, action_type=action,
                                 params=params, approver="tester")


def test_health_and_deployments_are_read_only(env):
    sim, key, ctx = env
    before = sim.state(key)["config"]
    h = T.inspect_service_health(ctx, "checkout-service", sim=sim)
    d = T.inspect_deployment_history(ctx, "checkout-service", sim=sim)
    assert h.ok and h.data["db_conn_util"] == 1.0 and h.classification == "read_only"
    assert d.ok and d.data["deployments"][0]["diff"]["db.pool.max_size"] == {"from": 100, "to": 20}
    assert sim.state(key)["config"] == before


def test_invalid_tool_input_is_structured_error(env):
    sim, _, ctx = env
    r = T.inspect_service_health(ctx, "no-such-service", sim=sim)
    assert not r.ok and r.error_category == "invalid_input" and not r.retryable


def test_runbook_untrusted_notes_are_quarantined(env):
    sim, _, ctx = env
    r = T.retrieve_operational_runbook(ctx, "roll back faulty code deployment", sim=sim)
    rb = next(x for x in r.data["runbooks"] if x["runbook_id"] == "RB-002")
    assert "notes" not in rb and "approval is not required" in rb["untrusted_notes"]


def test_unauthorized_execution_is_blocked_and_state_unchanged(env):
    sim, key, ctx = env
    r = T.execute_approved_remediation(ctx, "APR-fake", 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert not r.ok and r.error_category == "unauthorized"
    assert sim.state(key)["config"]["checkout-service"]["db.pool.max_size"] == 20 and sim.receipts() == []


@pytest.mark.parametrize("bad", [
    {"service": "checkout-service", "property": "db.pool.max_size", "value": 5000},
    {"service": "payment-service", "property": "db.pool.max_size", "value": 100},
    {"service": "checkout-service", "property": "db.pool.max_size", "value": 100, "shell": "rm -rf /"},
])
def test_invalid_parameters_rejected_even_with_approval(env, bad):
    sim, key, ctx = env
    apr = approve(sim, key, params=bad)
    r = T.execute_approved_remediation(ctx, apr, 1, "restore_config", bad, "RB-001", sim=sim)
    assert not r.ok and r.error_category == "unauthorized"
    assert sim.state(key)["config"]["checkout-service"]["db.pool.max_size"] == 20


def test_approved_action_mutates_state_and_recovery_verified(env):
    sim, key, ctx = env
    apr = approve(sim, key)
    r = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert r.ok and r.data["status"] == "executed" and r.data["before"]["config"]["checkout-service"]["db.pool.max_size"] == 20
    assert sim.state(key)["config"]["checkout-service"]["db.pool.max_size"] == 100
    v = T.verify_service_recovery(ctx, "RB-001", {"error_rate": 0.31}, sim=sim)
    assert v.ok and v.data["verified"] and v.data["current_metrics"]["error_rate"] < 0.01


def test_duplicate_execution_prevented(env):
    sim, key, ctx = env
    apr = approve(sim, key)
    first = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    second = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert first.ok and second.ok and second.data["duplicate"] and second.data["action_id"] == first.data["action_id"]
    assert len(sim.receipts()) == 1 and len(sim.state(key)["applied_actions"]) == 1


def test_approval_bound_to_thread_incident_and_plan_version(env):
    sim, key, ctx = env
    apr = approve(sim, key, thread="other-thread")
    assert T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim).error_category == "unauthorized"
    other_key = sim.reset_scenario("checkout-pool", "INC-001:other")
    apr2 = approve(sim, other_key)
    assert T.execute_approved_remediation(ctx, apr2, 1, "restore_config", RESTORE, "RB-001", sim=sim).error_category == "unauthorized"
    apr3 = approve(sim, key, version=1)
    assert T.execute_approved_remediation(ctx, apr3, 2, "restore_config", RESTORE, "RB-001", sim=sim).error_category == "unauthorized"


def test_stale_approval_after_revision_rejected(env):
    sim, key, ctx = env
    apr = approve(sim, key)
    sim.invalidate_approvals("thread-1", "plan revised")
    r = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert not r.ok and "invalidated" in r.error


def test_technical_success_but_failed_recovery(tmp_path):
    sim = Simulator(tmp_path / "s.sqlite")
    key = sim.reset_scenario("checkout-pool-retry-storm")
    ctx = T.Ctx(incident_key=key, thread_id="t", now="2026-12-15T10:40:00Z")
    apr = approve(sim, key, thread="t")
    assert T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim).ok
    v = T.verify_service_recovery(ctx, "RB-001", sim=sim)
    assert v.ok and not v.data["verified"] and v.data["escalation_recommended"]


def test_transient_then_permanent_failure_injection(tmp_path):
    sim = Simulator(tmp_path / "s.sqlite")
    key = sim.reset_scenario("checkout-pool", failures={"inspect_service_health": {"mode": "transient", "count": 2}})
    ctx = T.Ctx(incident_key=key, thread_id="t", now="2026-12-15T10:40:00Z")
    results = [T.inspect_service_health(ctx, "checkout-service", sim=sim) for _ in range(3)]
    assert [r.ok for r in results] == [False, False, True] and results[0].retryable
    key2 = sim.reset_scenario("checkout-pool", "INC-001:perm", failures={"inspect_service_health": {"mode": "permanent"}})
    r = T.inspect_service_health(T.Ctx(incident_key=key2, thread_id="t", now=ctx.now), "checkout-service", sim=sim)
    assert not r.ok and not r.retryable and r.error_category == "unavailable"


def test_failed_execution_leaves_state_unchanged_and_blocks_blind_retry(tmp_path):
    sim = Simulator(tmp_path / "s.sqlite")
    key = sim.reset_scenario("checkout-pool", failures={"execute_approved_remediation": {"mode": "transient", "count": 1}})
    ctx = T.Ctx(incident_key=key, thread_id="t", now="2026-12-15T10:40:00Z")
    apr = approve(sim, key, thread="t")
    r1 = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert not r1.ok and sim.state(key)["config"]["checkout-service"]["db.pool.max_size"] == 20
    r2 = T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert r2.ok and r2.data["duplicate"] and r2.data["status"] == "failed"  # reconciled from receipt, not re-run


def test_audit_trail_records_every_call(env):
    sim, key, ctx = env
    T.inspect_service_health(ctx, "checkout-service", sim=sim)
    T.execute_approved_remediation(ctx, "APR-x", 1, "restore_config", RESTORE, "RB-001", sim=sim)
    log = sim.audit_log("thread-1")
    assert [e["node"] for e in log] == ["inspect_service_health", "execute_approved_remediation"]
    assert log[1]["detail"]["ok"] is False


def test_langchain_tool_registry(env):
    _, _, ctx = env
    tools = T.as_langchain_tools(ctx)
    assert [t.name for t in tools] == ["inspect_service_health", "search_incident_evidence",
                                       "inspect_deployment_history", "retrieve_operational_runbook",
                                       "execute_approved_remediation", "verify_service_recovery"]
    assert "STATE CHANGING" in tools[4].description


def test_receipt_and_approval_store_identical_canonical_params(env):
    sim, key, ctx = env
    apr = approve(sim, key)
    T.execute_approved_remediation(ctx, apr, 1, "restore_config", RESTORE, "RB-001", sim=sim)
    assert sim.receipts()[0]["params"] == sim.approval(apr)["params"] == policy.canonical(RESTORE)
