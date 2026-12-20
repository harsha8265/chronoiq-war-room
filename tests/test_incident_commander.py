"""End-to-end LangGraph workflow tests with mocked models and mocked evidence search (no network)."""
import pytest

import incident_commander.workflow as W
from incident_commander import tools as T
from incident_commander.simulator import get_simulator

RESTORE = {"service": "checkout-service", "property": "db.pool.max_size", "value": 100}
OBJECTIVE = "Investigate the checkout outage and attempt to resolve it. Request my approval before making any changes."


def fake_evidence(sim, ctx, question):
    data = {"observation_cutoff": ctx.now, "evidence_count": 3, "answer": "Pool exhausted after config change [E01].",
            "abstain": False, "leading_hypothesis_id": "H1", "citations_valid": True,
            "evidence": [{"label": "E01", "source": "monitoring ALERT-5501", "doc_id": "DOC-013", "text": "pool 20/20",
                          "observed_ts": 1, "methods": ["dense"]},
                         {"label": "E02", "source": "config_audit CFG-AUDIT-9931", "doc_id": "DOC-011", "text": "100->20",
                          "observed_ts": 1, "methods": ["sparse"]}],
            "hypotheses": [{"id": "H1", "statement": "db pool reduction exhausted connections", "status": "Strongly supported",
                            "supporting": ["E01", "E02"], "contradicting": []},
                           {"id": "H2", "statement": "PayFlow gateway outage", "status": "Contradicted",
                            "supporting": [], "contradicting": ["E01"]}]}
    return data, ["monitoring ALERT-5501", "config_audit CFG-AUDIT-9931"]


class FakeLLM:
    """Commander raises -> deterministic fallback policy drives tool selection. Planner/report return fixtures."""

    def __init__(self, proposal=None, commander=None):
        self.proposal = proposal or dict(feasible=True, runbook_id="RB-001", action_type="restore_config", params=RESTORE,
                                         leading_hypothesis="DB pool reduced to 20 by CFG-9931",
                                         supporting_evidence=["monitoring ALERT-5501", "CFG-9931"])
        self.commander, self.calls = commander, []

    def __call__(self, schema, role, user, usage=None, fast=False):
        self.calls.append(role)
        if role == "ic_commander":
            if self.commander:
                return self.commander(schema, user)
            raise RuntimeError("model unavailable")  # exercises the deterministic fallback
        if role == "ic_planner":
            return schema(**self.proposal)
        return schema(summary="test summary", conclusion="test conclusion")


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_CHECKPOINT_DB", str(tmp_path / "agent.sqlite"))
    monkeypatch.setenv("INCIDENT_SIMULATOR_DB", str(tmp_path / "sim.sqlite"))
    monkeypatch.setenv("AGENT_RETRY_BACKOFF_S", "0")
    monkeypatch.setattr(T, "_evidence", fake_evidence)
    llm = FakeLLM()
    monkeypatch.setattr(W, "structured", llm)
    W._GRAPHS.clear()
    return llm


def pool(snap):
    return get_simulator().state(snap["incident_key"])["config"]["checkout-service"]["db.pool.max_size"]


def test_mandatory_end_to_end_approval(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE)
    tools = [h["tool"] for h in s["tool_history"]]
    assert {"inspect_service_health", "search_incident_evidence", "inspect_deployment_history",
            "retrieve_operational_runbook"} <= set(tools)
    assert s["awaiting_approval"] and s["status"] == "awaiting_approval"
    assert s["interrupt"]["proposal"]["params"] == RESTORE
    assert pool(s) == 20 and get_simulator().receipts() == []            # no mutation before approval
    s = W.resume(s["thread_id"], "approve", "sre-lead")
    assert s["receipt"]["status"] == "executed" and pool(s) == 100       # approved sandbox mutation
    assert s["verification"]["verified"] and s["status"] == "resolved"   # independent verification
    assert s["report"]["receipt"]["action_id"].startswith("ACT-") and s["report"]["status"] == "resolved"
    assert s["agent_s"] > 0 and s["approval_wait_s"] >= 0


def test_rejection_prevents_mutation(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE)
    s = W.resume(s["thread_id"], "reject", "sre-lead", "not during peak")
    assert s["status"] == "rejected" and pool(s) == 20 and get_simulator().receipts() == []
    assert "execute_approved_remediation" not in [h["tool"] for h in s["tool_history"]]


def test_revision_invalidates_approval_and_requires_fresh_one(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE)
    assert s["proposal"]["plan_version"] == 1
    s = W.resume(s["thread_id"], "revise", "sre-lead", "confirm rollback plan in the proposal")
    assert s["awaiting_approval"] and s["interrupt"]["plan_version"] == 2 and pool(s) == 20
    s = W.resume(s["thread_id"], "approve", "sre-lead")
    assert s["status"] == "resolved" and s["approval"]["plan_version"] == 2


def test_failed_recovery_is_not_resolved(agent):
    s = W.start_incident("checkout-pool-retry-storm", OBJECTIVE)
    s = W.resume(s["thread_id"], "approve")
    assert s["receipt"]["status"] == "executed" and not s["verification"]["verified"]
    assert s["status"] == "escalated" and "verification failed" in s["escalation_reason"]


def test_mandatory_transient_failure_retry(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE, failures={"inspect_service_health": {"mode": "transient", "count": 1}})
    health = [h for h in s["tool_history"] if h["tool"] == "inspect_service_health"]
    assert [h["ok"] for h in health][:2] == [False, True] and s["retries"] >= 1
    log = get_simulator().audit_log(s["thread_id"])
    assert any(e["kind"] == "retry" for e in log)                       # persisted execution history
    assert s["awaiting_approval"]


def test_permanent_failure_handled_without_retry_loop(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE, failures={"inspect_service_health": {"mode": "permanent"}})
    health = [h for h in s["tool_history"] if h["tool"] == "inspect_service_health" and h["attempt"] == 1]
    assert len(health) == 1 and "inspect_service_health" in s["failed_tools"]
    assert s["awaiting_approval"] or s["status"] == "escalated"


def test_insufficient_evidence_escalates(agent):
    agent.proposal = dict(feasible=False, insufficient_reason="root cause not confirmed")
    s = W.start_incident("inventory-unconfirmed", "Investigate the oversell and fix it.")
    assert s["status"] == "escalated" and not s["awaiting_approval"] and s["report"]["status"] == "escalated"


def test_policy_rejects_unsafe_plan(agent):
    agent.proposal = {**FakeLLM().proposal, "params": {**RESTORE, "value": 5000}}
    s = W.start_incident("checkout-pool", OBJECTIVE)
    assert s["status"] == "escalated" and "violates policy" in s["escalation_reason"] and pool(s) == 20


def test_mandatory_restart_and_resume(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE)
    tid, proposal = s["thread_id"], s["proposal"]
    W._GRAPHS.clear()                                                    # simulate application restart
    restored = W.snapshot(tid)
    assert restored["awaiting_approval"] and restored["proposal"] == proposal and restored["evidence"]
    with pytest.raises(ValueError):
        W.resume("TH-unknown", "approve")
    done = W.resume(tid, "approve")
    assert done["status"] == "resolved" and len(get_simulator().receipts()) == 1


def test_no_double_execution_on_resume_after_completion(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE)
    s = W.resume(s["thread_id"], "approve")
    with pytest.raises(ValueError):
        W.resume(s["thread_id"], "approve")
    assert len(get_simulator().receipts()) == 1


def test_tool_budget_enforced(agent, monkeypatch):
    monkeypatch.setenv("AGENT_MAX_TOOL_CALLS", "2")
    s = W.start_incident("checkout-pool", OBJECTIVE)
    assert s["status"] == "escalated" and "budget" in s["escalation_reason"] and s["tool_calls"] <= 3


def test_model_choice_is_validated(agent):
    def bad_commander(schema, user):  # asks for a non-existent tool -> fallback, never executed
        return schema.model_construct(action="call_tool", tool="execute_approved_remediation", tool_args={}, rationale="x")
    agent.commander = bad_commander
    s = W.start_incident("checkout-pool", OBJECTIVE)
    assert all(d["source"] != "model" or d["tool"] != "execute_approved_remediation" for d in s["decisions"])
    assert pool(s) == 20


def scripted(steps):
    it = iter(steps)

    def commander(schema, user):
        action, tool, args = next(it)
        return schema(action=action, tool=tool, tool_args=args, rationale=f"scripted {action} {tool}")
    return commander


def test_routing_follows_commander_decisions(agent):
    agent.commander = scripted([("call_tool", "search_incident_evidence", {"question": "why?"}),
                                ("call_tool", "retrieve_operational_runbook", {"query": "db pool"}),
                                ("call_tool", "inspect_deployment_history", {"service": "checkout-service"}),
                                ("propose_remediation", None, {})])
    a = W.start_incident("checkout-pool", OBJECTIVE)
    agent.commander = scripted([("call_tool", "inspect_service_health", {"service": "inventory-service"}),
                                ("escalate", None, {})])
    b = W.start_incident("inventory-unconfirmed", "Investigate the oversell.")
    assert [h["tool"] for h in a["tool_history"]] == ["search_incident_evidence", "retrieve_operational_runbook",
                                                      "inspect_deployment_history"]
    assert a["awaiting_approval"]
    assert [h["tool"] for h in b["tool_history"]] == ["inspect_service_health"] and b["status"] == "escalated"


def test_precondition_forces_runbook_before_planning(agent):
    agent.commander = scripted([("call_tool", "search_incident_evidence", {"question": "why?"}),
                                ("propose_remediation", None, {}),
                                ("call_tool", "inspect_deployment_history", {}),
                                ("propose_remediation", None, {})])
    s = W.start_incident("checkout-pool", OBJECTIVE)
    assert [d["source"] for d in s["decisions"]][:2] == ["model", "precondition"]
    assert "retrieve_operational_runbook" in [h["tool"] for h in s["tool_history"]]


def test_commander_explicit_argument_fields_map_to_tool_args():
    d = W.CommanderDecision(action="call_tool", tool="inspect_service_health", service="checkout-service", rationale="x")
    assert d.resolved_args() == {"service": "checkout-service"}
    q = W.CommanderDecision(action="call_tool", tool="retrieve_operational_runbook", query="db pool", rationale="x")
    assert q.resolved_args() == {"query": "db pool"}


def test_precondition_escalates_when_evidence_tool_failed(agent):
    agent.commander = scripted([("call_tool", "search_incident_evidence", {"question": "why?"}),
                                ("propose_remediation", None, {})])
    s = W.start_incident("checkout-pool", OBJECTIVE, failures={"search_incident_evidence": {"mode": "permanent"}})
    assert s["status"] == "escalated" and "evidence is unavailable" in s["escalation_reason"]
    assert [h["tool"] for h in s["tool_history"]].count("search_incident_evidence") == 1


def test_reused_week2_graphs_never_inherit_a_checkpointer():
    from workflows import investigation as WK2
    for build in (WK2.build_workflow, WK2.build_fast_workflow, WK2.build_single_workflow):
        assert build().checkpointer is False


def test_planner_explicit_fields_assemble_params():
    p = W.Proposal(feasible=True, runbook_id="RB-001", action_type="restore_config", target_service="checkout-service",
                   config_property="db.pool.max_size", config_value=100.0)
    assert W.assemble_params(p) == RESTORE
    r = W.Proposal(feasible=True, action_type="rollback_deployment", target_service="checkout-service", target_version="v2.4.0")
    assert W.assemble_params(r) == {"service": "checkout-service", "target_version": "v2.4.0"}


def test_audit_records_single_approval_request_and_decision(agent):
    s = W.start_incident("checkout-pool", OBJECTIVE)
    s = W.resume(s["thread_id"], "approve")
    kinds = [e["kind"] for e in get_simulator().audit_log(s["thread_id"])]
    assert kinds.count("approval_requested") == 1 and kinds.count("approval_decision") == 1
    assert kinds[-1] == "terminal"
