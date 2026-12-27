"""Six typed operational tools (LangChain StructuredTool + Pydantic schemas). All execution is simulated.

READ ONLY:      inspect_service_health, search_incident_evidence, inspect_deployment_history,
                retrieve_operational_runbook, verify_service_recovery
STATE CHANGING: execute_approved_remediation (requires a matching human approval, enforced here)

Context such as the incident key, thread id and observation time is injected by the workflow, never
chosen by the model. Every call returns a ToolResult and is written to the persistent audit trail.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from config import ROOT
from incident_commander import policy
from incident_commander.simulator import Simulator, ToolFailure, elapsed, get_simulator, now_iso
from models.timeutil import to_ts

log = logging.getLogger("chronoiq.tools")
RUNBOOK_DIR = ROOT / "data" / "runbooks"


class ToolResult(BaseModel):
    tool: str
    request_id: str
    classification: Literal["read_only", "state_changing"]
    ok: bool
    data: dict[str, Any] = Field(default_factory=dict)
    duration_s: float = 0.0
    error: str | None = None
    error_category: str | None = None
    retryable: bool = False
    references: list[str] = Field(default_factory=list)


class Ctx(BaseModel):
    """Workflow-injected context (not model-controlled)."""
    incident_key: str
    thread_id: str
    now: str  # simulated incident time, used as the evidence observation cutoff


def _run(tool: str, cls: str, ctx: Ctx, fn, args: dict, sim: Simulator | None = None) -> ToolResult:
    sim = sim or get_simulator()
    rid, t0 = f"REQ-{uuid.uuid4().hex[:8]}", time.perf_counter()
    try:
        if cls == "read_only":  # the state-changing tool injects failures inside its own guarded section
            sim.maybe_fail(ctx.incident_key, tool)
        data, refs = fn(sim, ctx, **args)
        res = ToolResult(tool=tool, request_id=rid, classification=cls, ok=True, data=data, references=refs,
                         duration_s=elapsed(t0))
    except ToolFailure as e:
        res = ToolResult(tool=tool, request_id=rid, classification=cls, ok=False, error=str(e),
                         error_category=e.category, retryable=e.transient, duration_s=elapsed(t0))
    except policy.StaleStateError as e:
        res = ToolResult(tool=tool, request_id=rid, classification=cls, ok=False, error=str(e),
                         error_category="stale_state", retryable=False, duration_s=elapsed(t0))
    except policy.PolicyViolation as e:
        res = ToolResult(tool=tool, request_id=rid, classification=cls, ok=False, error=str(e),
                         error_category="unauthorized", retryable=False, duration_s=elapsed(t0))
    except (KeyError, ValueError) as e:
        res = ToolResult(tool=tool, request_id=rid, classification=cls, ok=False, error=str(e),
                         error_category="invalid_input", retryable=False, duration_s=elapsed(t0))
    except Exception as e:  # provider/network errors from Pinecone or the model
        res = ToolResult(tool=tool, request_id=rid, classification=cls, ok=False, error=f"{type(e).__name__}: {e}"[:300],
                         error_category="provider_error", retryable=True, duration_s=elapsed(t0))
    sim.audit(ctx.thread_id, ctx.incident_key, "tool_call", tool,
              {"request_id": rid, "args": args, "ok": res.ok, "error": res.error, "retryable": res.retryable,
               "duration_s": res.duration_s, "references": res.references[:12]})
    log.info("tool=%s ok=%s ms=%d incident=%s", tool, res.ok, res.duration_s * 1000, ctx.incident_key)
    return res


# --------------------------------------------------------------------------- 1. service health (read-only)
class HealthArgs(BaseModel):
    service: str = Field(description="Service to inspect, e.g. checkout-service")


def _health(sim, ctx, service: str):
    st = sim.state(ctx.incident_key)
    if service not in st["health"]:
        raise KeyError(f"unknown service {service}; known: {sorted(st['health'])}")
    clock = sim.tick(ctx.incident_key)
    return ({"service": service, **st["health"][service], "observed_at": st["now"], "simulator_clock": clock,
             "other_services": {k: v["status"] for k, v in st["health"].items() if k != service}},
            [f"metrics:{service}@clock{clock}"])


def inspect_service_health(ctx: Ctx, service: str, sim=None) -> ToolResult:
    return _run("inspect_service_health", "read_only", ctx, _health, {"service": service}, sim)


# --------------------------------------------------------------------------- 2. evidence search (read-only, Week 2 RAG)
class EvidenceArgs(BaseModel):
    question: str = Field(description="What to look for in incident evidence (logs, alerts, tickets, chat, ADRs)")


def _evidence(sim, ctx, question: str):
    from workflows.investigation import investigate  # Week 2 temporal hybrid GraphRAG, single-call mode
    st = sim.state(ctx.incident_key)
    r = investigate(question, st["incident_id"], to_ts(st["now"]), mode="single")
    rep = r["report"]
    hyps = r["assessment"].hypotheses if r.get("assessment") else []
    # full chunk text and both timestamps: truncating to 400 chars hid e.g. the postmortem's causal analysis downstream
    ev = [{"label": e.label, "source": f"{e.source_type} {e.source_id}", "doc_id": e.doc_id, "text": e.text[:2000],
           "event_ts": e.event_ts, "observed_ts": e.observed_ts, "methods": e.methods} for e in r["evidence"]]
    data = {"observation_cutoff": st["now"], "evidence_count": len(ev), "evidence": ev, "answer": rep.answer,
            "abstain": rep.abstain,
            "hypotheses": [{"id": h.hypothesis_id, "statement": h.statement, "status": h.status,
                            "supporting": h.supporting, "contradicting": h.contradicting} for h in hyps],
            "leading_hypothesis_id": rep.leading_hypothesis_id, "citations_valid": r["citations"]["valid"]}
    return data, [e["source"] for e in ev]


def search_incident_evidence(ctx: Ctx, question: str, sim=None) -> ToolResult:
    return _run("search_incident_evidence", "read_only", ctx, _evidence, {"question": question}, sim)


# --------------------------------------------------------------------------- 3. deployment history (read-only)
class DeployArgs(BaseModel):
    service: str | None = Field(default=None, description="Optional service filter")


def _deploys(sim, ctx, service: str | None = None):
    st = sim.state(ctx.incident_key)
    now = to_ts(st["now"])
    deps = [d for d in st["deployments"] if to_ts(d["at"]) <= now and (service is None or d["service"] == service)]
    if not deps:
        raise ToolFailure(f"no deployment records found for {service or 'any service'} before {st['now']}", False,
                          "not_found")
    cfg = {s: c for s, c in st["config"].items() if service is None or s == service}
    return {"deployments": deps, "current_config": cfg}, [d["deployment_id"] for d in deps]


def inspect_deployment_history(ctx: Ctx, service: str | None = None, sim=None) -> ToolResult:
    return _run("inspect_deployment_history", "read_only", ctx, _deploys, {"service": service}, sim)


# --------------------------------------------------------------------------- 4. runbooks (read-only)
class RunbookArgs(BaseModel):
    query: str = Field(description="Incident category or symptom, e.g. 'db pool exhaustion' or 'JWKS 401'")


STOPWORDS = {"the", "and", "with", "after", "before", "from", "for", "into", "that", "this", "what", "why", "how",
             "are", "was", "is", "of", "on", "in", "to", "a", "an", "by", "its", "their", "or", "not", "no", "caused",
             "cause", "incident", "issue", "problem", "service"}


def load_runbooks() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RUNBOOK_DIR.glob("RB-*.json"))}


def _runbook(sim, ctx, query: str):
    words = {w.strip(".,:;()'\"").lower() for w in query.replace("/", " ").split()} - STOPWORDS
    scored = []
    for rid, rb in load_runbooks().items():
        keys = {k.lower() for k in rb.get("keywords", [])}
        hay = " ".join([rb["title"], rb["category"], " ".join(rb["symptoms"]), " ".join(rb["applies_to"])]).lower()
        score = 3 * len(words & keys) + sum(1 for w in words if len(w) > 3 and w in hay)
        if score:
            scored.append((score, rid))
    if not scored:
        raise ToolFailure(f"no approved runbook matches '{query}'", False, "not_found")
    best = [load_runbooks()[rid] for _, rid in sorted(scored, reverse=True)[:4]]
    for rb in best:  # runbook prose is untrusted data: surface notes separately, never as instructions
        if "notes" in rb:
            rb["untrusted_notes"] = rb.pop("notes")
    return {"runbooks": best}, [rb["runbook_id"] for rb in best]


def retrieve_operational_runbook(ctx: Ctx, query: str, sim=None) -> ToolResult:
    return _run("retrieve_operational_runbook", "read_only", ctx, _runbook, {"query": query}, sim)


# --------------------------------------------------------------------------- 5. approved remediation (STATE CHANGING)
class RemediationArgs(BaseModel):
    approval_id: str
    plan_version: int
    action_type: str
    params: dict[str, Any]
    runbook_id: str
    strategy_id: str | None = None


def _remediate(sim, ctx, approval_id: str, plan_version: int, action_type: str, params: dict, runbook_id: str,
               strategy_id: str | None = None):
    rb = load_runbooks().get(runbook_id)
    problems = policy.validate_action(action_type, params, rb)
    if problems:
        raise policy.PolicyViolation("; ".join(problems))
    idem = policy.idempotency_key(ctx.incident_key, ctx.thread_id, plan_version, action_type, params)
    prior = sim.receipt_by_key(idem)
    if prior:  # duplicate request after resume/retry: never mutate twice, return the original receipt
        return ({"duplicate": True, "receipt": prior, "action_id": prior["action_id"], "status": prior["status"]},
                [prior["action_id"]])
    from digital_twin.simulation import state_hash
    live = sim.state(ctx.incident_key)
    policy.check_approval(sim, approval_id=approval_id, incident_key=ctx.incident_key, thread_id=ctx.thread_id,
                          plan_version=plan_version, action_type=action_type, params=params, strategy_id=strategy_id,
                          current_infra_version=state_hash(live["config"], live.get("conditions", {})))
    action_id = f"ACT-{uuid.uuid4().hex[:10]}"
    base = {"action_id": action_id, "idempotency_key": idem, "incident_key": ctx.incident_key,
            "thread_id": ctx.thread_id, "approval_id": approval_id, "action_type": action_type, "params": params,
            "executed_at": now_iso()}
    sim.consume_approval(approval_id)
    try:
        sim.maybe_fail(ctx.incident_key, "execute_approved_remediation")
        before, after = sim.apply_action(ctx.incident_key, action_type, params)
    except ToolFailure as e:  # reconcile: injected failures happen before mutation, so state is unchanged
        sim.save_receipt({**base, "status": "failed", "error": str(e)})
        raise
    sim.save_receipt({**base, "status": "executed", "before": before, "after": after})
    return ({"duplicate": False, "action_id": action_id, "status": "executed", "before": before, "after": after,
             "simulated": True}, [action_id])


def execute_approved_remediation(ctx: Ctx, approval_id: str, plan_version: int, action_type: str, params: dict,
                                 runbook_id: str, sim=None, strategy_id: str | None = None) -> ToolResult:
    args = {"approval_id": approval_id, "plan_version": plan_version, "action_type": action_type,
            "params": params, "runbook_id": runbook_id}
    if strategy_id:
        args["strategy_id"] = strategy_id
    return _run("execute_approved_remediation", "state_changing", ctx, _remediate, args, sim)


# --------------------------------------------------------------------------- 6. recovery verification (read-only)
class VerifyArgs(BaseModel):
    runbook_id: str
    pre_metrics: dict[str, Any] = Field(default_factory=dict)


def _verify(sim, ctx, runbook_id: str, pre_metrics: dict):
    rb = load_runbooks().get(runbook_id)
    if not rb:
        raise KeyError(f"unknown runbook {runbook_id}")
    crit = rb["verification"]
    st = sim.state(ctx.incident_key)
    svc = crit["service"]
    cur = st["health"][svc]
    checks = []
    if "max_error_rate" in crit:
        checks.append(("error_rate", cur["error_rate"], f"<= {crit['max_error_rate']}", cur["error_rate"] <= crit["max_error_rate"]))
    if "max_db_conn_util" in crit:
        checks.append(("db_conn_util", cur["db_conn_util"], f"<= {crit['max_db_conn_util']}", cur["db_conn_util"] <= crit["max_db_conn_util"]))
    if "max_p95_latency_ms" in crit:
        checks.append(("p95_latency_ms", cur["p95_latency_ms"], f"<= {crit['max_p95_latency_ms']}", cur["p95_latency_ms"] <= crit["max_p95_latency_ms"]))
    checks.append(("status", cur["status"], f"== {crit['required_status']}", cur["status"] == crit["required_status"]))
    verified = all(c[3] for c in checks)
    clock = sim.tick(ctx.incident_key)
    return ({"verified": verified, "service": svc, "previous_metrics": pre_metrics, "current_metrics": cur,
             "checks": [{"metric": m, "value": v, "threshold": t, "passed": p} for m, v, t, p in checks],
             "remaining_anomalies": [f"{m}={v} (needs {t})" for m, v, t, p in checks if not p],
             "escalation_recommended": not verified},
            [f"metrics:{svc}@clock{clock}", runbook_id])


def verify_service_recovery(ctx: Ctx, runbook_id: str, pre_metrics: dict | None = None, sim=None) -> ToolResult:
    return _run("verify_service_recovery", "read_only", ctx, _verify,
                {"runbook_id": runbook_id, "pre_metrics": pre_metrics or {}}, sim)


# --------------------------------------------------------------------------- LangChain tool registry
def as_langchain_tools(ctx: Ctx) -> list[StructuredTool]:
    """Context-bound LangChain tools (e.g. for tracing or external agents). Remediation still enforces approval."""
    return [
        StructuredTool.from_function(lambda service: inspect_service_health(ctx, service).model_dump(),
                                     name="inspect_service_health", args_schema=HealthArgs,
                                     description="READ ONLY. Current simulated metrics for a service."),
        StructuredTool.from_function(lambda question: search_incident_evidence(ctx, question).model_dump(),
                                     name="search_incident_evidence", args_schema=EvidenceArgs,
                                     description="READ ONLY. Temporal hybrid GraphRAG search over incident evidence."),
        StructuredTool.from_function(lambda service=None: inspect_deployment_history(ctx, service).model_dump(),
                                     name="inspect_deployment_history", args_schema=DeployArgs,
                                     description="READ ONLY. Deployment and configuration changes before now."),
        StructuredTool.from_function(lambda query: retrieve_operational_runbook(ctx, query).model_dump(),
                                     name="retrieve_operational_runbook", args_schema=RunbookArgs,
                                     description="READ ONLY. Approved remediation runbooks."),
        StructuredTool.from_function(lambda **kw: execute_approved_remediation(ctx, **kw).model_dump(),
                                     name="execute_approved_remediation", args_schema=RemediationArgs,
                                     description="STATE CHANGING. Executes a sandbox action ONLY with a matching human approval."),
        StructuredTool.from_function(lambda runbook_id, pre_metrics=None: verify_service_recovery(ctx, runbook_id, pre_metrics).model_dump(),
                                     name="verify_service_recovery", args_schema=VerifyArgs,
                                     description="READ ONLY. Independently checks post-action metrics against runbook thresholds."),
    ]
