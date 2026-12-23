"""Deterministic authorization and policy layer. Safety never depends on model output.

- Action allowlist: only runbook-defined sandbox actions, with parameters inside the runbook's bounds.
- Approvals are created only from a human decision delivered through the LangGraph resume value
  (never from model output), bound to incident, thread, plan version, action and exact parameters.
- Execution re-validates everything at the execution boundary (see tools.execute_approved_remediation).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from incident_commander.simulator import Simulator

ALLOWED_ACTIONS = {"restore_config", "rollback_deployment", "restart_service", "failover_payment_processor"}
READ_ONLY_TOOLS = ("inspect_service_health", "search_incident_evidence", "inspect_deployment_history",
                   "retrieve_operational_runbook")


class PolicyViolation(Exception):
    pass


class StaleStateError(PolicyViolation):
    """The approved plan was simulated against an infrastructure version that is no longer current."""


def canonical(params: dict) -> str:
    return json.dumps(params, sort_keys=True, separators=(",", ":"))


def idempotency_key(incident_key: str, thread_id: str, plan_version: int, action_type: str, params: dict) -> str:
    raw = f"{incident_key}|{thread_id}|{plan_version}|{action_type}|{canonical(params)}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def validate_action(action_type: str, params: dict, runbook: dict | None) -> list[str]:
    """Return a list of violations (empty = allowed)."""
    problems: list[str] = []
    if action_type not in ALLOWED_ACTIONS:
        return [f"action '{action_type}' is not on the sandbox allowlist"]
    if not runbook:
        return ["no operational runbook supports this action"]
    if runbook.get("action_type") != action_type:
        problems.append(f"runbook {runbook.get('runbook_id')} does not permit '{action_type}'")
    allowed: dict[str, Any] = runbook.get("allowed_parameters", {})
    for k in params:
        if k not in allowed:
            problems.append(f"parameter '{k}' is not permitted by {runbook['runbook_id']}")
    for k, rule in allowed.items():
        if k not in params:
            problems.append(f"missing required parameter '{k}'")
            continue
        v = params[k]
        if isinstance(rule, list) and v not in rule:
            problems.append(f"{k}={v!r} not in allowed values {rule}")
        if isinstance(rule, dict):
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                problems.append(f"{k} must be numeric")
            elif not rule.get("min", v) <= v <= rule.get("max", v):
                problems.append(f"{k}={v} outside allowed range [{rule.get('min')}, {rule.get('max')}]")
    return problems


def grant_approval(sim: Simulator, *, incident_key: str, thread_id: str, plan_version: int, action_type: str,
                   params: dict, approver: str, comment: str = "", strategy_id: str | None = None,
                   infra_version: str | None = None) -> str:
    """Called only by the workflow after a HUMAN 'approve' resume value. Returns the approval id."""
    approval_id = f"APR-{uuid.uuid4().hex[:10]}"
    sim.invalidate_approvals(thread_id, "superseded by new approval")
    sim.record_approval({"approval_id": approval_id, "incident_key": incident_key, "thread_id": thread_id,
                         "plan_version": plan_version, "action_type": action_type, "params": params,
                         "decision": "approve", "approver": approver, "comment": comment, "status": "active",
                         "strategy_id": strategy_id, "infra_version": infra_version})
    return approval_id


def check_approval(sim: Simulator, *, approval_id: str, incident_key: str, thread_id: str, plan_version: int,
                   action_type: str, params: dict, strategy_id: str | None = None,
                   current_infra_version: str | None = None) -> None:
    """Raise PolicyViolation unless a matching, active, human-granted approval exists."""
    rec = sim.approval(approval_id) if approval_id else None
    if not rec:
        raise PolicyViolation("no approval record: state-changing actions require explicit human approval")
    if rec["decision"] != "approve":
        raise PolicyViolation(f"approval {approval_id} is a '{rec['decision']}' decision")
    if rec["status"] == "consumed":
        raise PolicyViolation(f"approval {approval_id} was already used (no approval reuse)")
    if rec["status"] != "active":
        raise PolicyViolation(f"approval {approval_id} is {rec['status']} (stale)")
    mismatches = [name for name, a, b in (("incident", rec["incident_key"], incident_key),
                                          ("thread", rec["thread_id"], thread_id),
                                          ("plan_version", rec["plan_version"], plan_version),
                                          ("action", rec["action_type"], action_type),
                                          ("parameters", rec["params"], canonical(params))) if a != b]
    if rec.get("strategy_id") and rec["strategy_id"] != strategy_id:
        mismatches.append("strategy")
    if mismatches:
        raise PolicyViolation(f"approval {approval_id} does not match this request: {', '.join(mismatches)}")
    if rec.get("infra_version") and current_infra_version and rec["infra_version"] != current_infra_version:
        raise StaleStateError(f"infrastructure changed since approval (approved {rec['infra_version']}, now "
                              f"{current_infra_version}): re-simulate and re-approve")
