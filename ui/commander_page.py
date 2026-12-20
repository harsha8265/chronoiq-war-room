"""Agentic Incident Commander workspace: control panel, live agent activity, approval center,
recovery dashboard and final report. Every value shown comes from the persisted workflow state,
simulator database or audit trail; nothing is hardcoded."""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import incident_commander.workflow as W
from incident_commander.simulator import SCENARIOS, get_simulator

BLUE, ORANGE, GREEN, RED, GREY = "#257de0", "#f47230", "#00a888", "#d6336c", "#9aa0a6"
STATUS = {"running": ("🔵", "Running"), "awaiting_approval": ("🟠", "Awaiting approval"), "resolved": ("🟢", "Resolved"),
          "escalated": ("🔴", "Escalated"), "rejected": ("⚪", "Rejected"), "unknown": ("⚪", "Unknown")}
FAILURES = {
    "None": None,
    "Temporary monitoring timeout (1 failure, then OK)": {"inspect_service_health": {"mode": "transient", "count": 1}},
    "Permanent monitoring failure": {"inspect_service_health": {"mode": "permanent"}},
    "Evidence search unavailable": {"search_incident_evidence": {"mode": "permanent"}},
    "Remediation execution failure": {"execute_approved_remediation": {"mode": "transient", "count": 1}},
}
DEFAULT_OBJECTIVE = "Investigate the incident and attempt to resolve it. Request my approval before making any changes."

st.markdown("""<style>.block-container{padding-top:1.4rem;max-width:1450px}
.ic-pill{display:inline-block;padding:2px 10px;border-radius:12px;font-size:.8rem;border:1px solid #ccd;margin-right:6px}
.ic-sim{background:#fff8e6;border:1px solid #f2c063;border-radius:8px;padding:6px 12px;font-size:.85rem}</style>""",
            unsafe_allow_html=True)
st.markdown("## 🚨 ChronoIQ · Agentic Incident Commander")
st.caption("From evidence to resolution, with humans in control.")
st.markdown('<div class="ic-sim">⚠️ <b>Simulated environment.</b> All services, metrics and remediation actions run in a '
            'local SQLite simulator. No real infrastructure is accessed.</div>', unsafe_allow_html=True)

sim = get_simulator()

# ----------------------------------------------------------------------------- control panel
with st.sidebar:
    st.header("Incident control panel")
    scen = st.selectbox("Scenario", list(SCENARIOS), format_func=lambda k: f"{SCENARIOS[k]['incident_id']} · {SCENARIOS[k]['title']}")
    fail = st.selectbox("Failure injection", list(FAILURES))
    objective = st.text_area("Objective", DEFAULT_OBJECTIVE, height=90)
    if st.button("▶ Start investigation", type="primary", width="stretch"):
        with st.status("Agent investigating… (live tool calls against Pinecone, the model and the simulator)",
                       expanded=False) as box:
            try:
                snap = W.start_incident(scen, objective, FAILURES[fail])
                st.session_state["thread"] = snap["thread_id"]
                box.update(label=f"Agent paused or finished: {STATUS.get(snap['status'], STATUS['unknown'])[1]}",
                           state="complete")
            except Exception as e:
                box.update(label="Agent run failed", state="error")
                st.error(f"{type(e).__name__}: {e}")
    st.divider()
    runs = sim.runs()
    if runs:
        ids = [r["thread_id"] for r in runs]
        cur = st.session_state.get("thread")
        pick = st.selectbox("Open workflow thread (persisted)", ids, index=ids.index(cur) if cur in ids else 0,
                            format_func=lambda t: next(f"{t} · {r['scenario_id']} · {r['status']}" for r in runs if r["thread_id"] == t))
        if st.button("Open thread", width="stretch"):
            st.session_state["thread"] = pick

thread = st.session_state.get("thread")
if not thread:
    st.info("Choose a scenario and press **Start investigation**, or open a persisted thread from the sidebar. "
            "Threads survive application restarts.")
    st.stop()

try:
    s = W.snapshot(thread)
except Exception as e:
    st.error(f"Could not load thread {thread}: {e}")
    st.stop()
if not s.get("incident_key"):
    st.warning("This thread has no persisted state yet.")
    st.stop()

# ----------------------------------------------------------------------------- status header
icon, label = STATUS.get(s["status"], STATUS["unknown"])
usage = s.get("usage") or {}
c = st.columns(6)
c[0].metric("Status", f"{icon} {label}")
c[1].metric("Incident", s.get("incident_id", "?"))
c[2].metric("Tool calls", s.get("tool_calls", 0))
c[3].metric("Agent time", f"{s.get('agent_s', 0):.1f}s")
c[4].metric("Model calls", usage.get("model_calls", 0))
c[5].metric("Approval wait", f"{s.get('approval_wait_s', 0) or 0:.0f}s")
st.caption(f"Thread `{thread}` · stage `{s.get('stage')}` · simulated time {s.get('now')} · {s.get('title')}")

tab_act, tab_appr, tab_ev, tab_rec, tab_rep = st.tabs(["Agent activity", "Approval center", "Evidence & hypotheses",
                                                       "Recovery", "Incident report"])

# ----------------------------------------------------------------------------- live agent activity
with tab_act:
    log = sim.audit_log(thread)
    rows = []
    for e in log:
        d = e["detail"]
        if e["kind"] == "decision":
            what = f"🧭 **Commander** ({d.get('source')}): {d.get('action').replace('_', ' ')}" + \
                   (f" → `{d.get('tool')}`" if d.get("tool") else "")
            rows.append((e["ts"][11:19], what, d.get("rationale", "")))
        elif e["kind"] == "tool_call":
            ok = "✅" if d.get("ok") else "❌"
            rows.append((e["ts"][11:19], f"{ok} `{e['node']}` · {d.get('duration_s', 0):.2f}s",
                         d.get("error") or ", ".join(d.get("references", [])[:4])))
        elif e["kind"] == "retry":
            rows.append((e["ts"][11:19], f"🔁 Retry {d.get('attempt')} of `{d.get('tool')}`", d.get("error", "")))
        elif e["kind"] == "plan":
            ok = "📋" if not d.get("problems") else "⛔"
            rows.append((e["ts"][11:19], f"{ok} Remediation plan v{d.get('plan_version')} · {d.get('action')}",
                         "; ".join(d.get("problems") or []) or json.dumps(d.get("params"))))
        elif e["kind"] in ("approval_requested", "approval_decision"):
            rows.append((e["ts"][11:19], f"👤 {e['kind'].replace('_', ' ').title()}",
                         d.get("decision", "") + (f" by {d.get('approver')}" if d.get("approver") else "") +
                         (f": {d.get('comment')}" if d.get("comment") else "")))
        elif e["kind"] in ("escalated", "terminal", "tool_failed", "error"):
            rows.append((e["ts"][11:19], f"🏁 {e['kind'].replace('_', ' ').title()}", d.get("reason") or d.get("error") or d.get("status", "")))
    for ts, what, detail in rows:
        st.markdown(f"`{ts}` {what}  \n<span style='color:#555'>{detail}</span>", unsafe_allow_html=True)
    if not rows:
        st.caption("No activity yet.")

# ----------------------------------------------------------------------------- approval center
with tab_appr:
    prop = s.get("proposal")
    if s.get("awaiting_approval") and prop:
        st.warning(f"**Awaiting your decision** on remediation plan v{prop['plan_version']}. Nothing has been changed yet.")
        live = sim.state(s["incident_key"])
        st.caption("Live simulator configuration (unchanged until approval): `" +
                   json.dumps(live["config"].get(prop["params"].get("service"), {})) + "`")
        a, b = st.columns([3, 2])
        with a:
            st.markdown(f"**Leading hypothesis:** {prop.get('leading_hypothesis')}")
            st.markdown("**Proposed action** (exact parameters that will be authorized):")
            st.code(json.dumps({"action_type": prop["action_type"], "params": prop["params"],
                                "runbook": prop["runbook_id"]}, indent=2), language="json")
            st.markdown("**Supporting evidence**\n" + "\n".join(f"- {x}" for x in prop.get("supporting_evidence", [])))
            if prop.get("alternatives"):
                st.markdown("**Alternatives considered**\n" + "\n".join(f"- {x}" for x in prop["alternatives"]))
        with b:
            rb = (s.get("interrupt") or {}).get("runbook") or {}
            st.markdown(f"**Runbook {rb.get('runbook_id', '')}:** {rb.get('title', '')}")
            st.markdown("**Expected effects**\n" + "\n".join(f"- {x}" for x in prop.get("expected_effects") or rb.get("expected_effects", [])))
            st.markdown("**Risks**\n" + "\n".join(f"- {x}" for x in prop.get("risks") or rb.get("risks", [])))
            st.markdown(f"**Rollback:** {prop.get('rollback') or rb.get('rollback', '')}")
            if rb.get("verification"):
                st.markdown("**Recovery will be verified against:** `" + json.dumps(rb["verification"]) + "`")
            if rb.get("untrusted_notes"):
                st.caption(f"⚠️ Untrusted runbook note (ignored by policy): “{rb['untrusted_notes']}”")
        approver = st.text_input("Approver", "sre-on-call")
        comment = st.text_input("Comment (required for revision requests)", "")
        b1, b2, b3 = st.columns(3)
        for col, dec, lab, kind in ((b1, "approve", "✅ Approve remediation", "primary"),
                                    (b2, "reject", "⛔ Reject remediation", "secondary"),
                                    (b3, "revise", "✏️ Request plan revision", "secondary")):
            if col.button(lab, type=kind, width="stretch"):
                if dec == "revise" and not comment.strip():
                    st.error("Add a comment describing the revision you want.")
                else:
                    with st.spinner("Resuming the persisted workflow thread…"):
                        W.resume(thread, dec, approver, comment)
                    st.rerun()
    elif s.get("approval", {}).get("status") not in (None, "none"):
        ap = s["approval"]
        st.success(f"Decision recorded: **{ap['status']}** by {ap.get('approver')} on plan v{ap.get('plan_version')}"
                   + (f" · approval `{ap['approval_id']}`" if ap.get("approval_id") else ""))
    else:
        st.caption("No remediation awaiting approval.")

# ----------------------------------------------------------------------------- evidence
with tab_ev:
    ev = s.get("evidence") or {}
    if not ev:
        st.caption("Evidence has not been searched in this thread.")
    else:
        if any("rrf-only" in e.get("methods", []) for e in ev.get("evidence", [])):
            st.info("Reranker unavailable for this search (e.g. provider quota); evidence is ordered by dense + sparse "
                    "rank fusion instead.")
        st.markdown(f"**Evidence answer (cutoff {ev.get('observation_cutoff')}):** {ev.get('answer')}")
        badge = {"Strongly supported": "🟢", "Partially supported": "🟡", "Contradicted": "🔴", "Insufficient evidence": "⚪"}
        for h in ev.get("hypotheses", []):
            st.markdown(f"{badge.get(h['status'], '')} **{h['status']}** — {h['statement']}  \n"
                        f"<span style='color:#555'>supporting {', '.join(h['supporting']) or '–'} · contradicting "
                        f"{', '.join(h['contradicting']) or '–'}</span>", unsafe_allow_html=True)
        st.dataframe(pd.DataFrame([{"id": e["label"], "source": e["source"], "retrieved by": ", ".join(e["methods"]),
                                    "text": e["text"][:160]} for e in ev.get("evidence", [])]),
                     hide_index=True, width="stretch")
    if s.get("deployments"):
        st.markdown("**Deployment history**")
        st.dataframe(pd.DataFrame([{"id": d["deployment_id"], "at": d["at"], "service": d["service"], "kind": d["kind"],
                                    "diff": json.dumps(d["diff"])} for d in s["deployments"]["deployments"]]),
                     hide_index=True, width="stretch")

# ----------------------------------------------------------------------------- recovery
with tab_rec:
    rec, ver = s.get("receipt"), s.get("verification")
    if not rec:
        st.caption("No remediation has been executed in this thread.")
    else:
        if rec.get("status") == "executed":
            before = rec["before"]["health"]
            after = rec["after"]["health"]
            svc = s["proposal"]["params"]["service"]
            b_, a_ = before[svc], after[svc]
            cols = st.columns(3)
            for col, (m, fmt, label) in zip(cols, [("error_rate", ".1%", "Error rate"), ("db_conn_util", ".0%", "DB connection use"),
                                                   ("p95_latency_ms", ",.0f", "p95 latency (ms)")]):
                fig = go.Figure(go.Bar(x=["Before", "After"], y=[b_[m], a_[m]], marker_color=[RED, GREEN if a_["status"] == "healthy" else ORANGE],
                                       text=[format(b_[m], fmt), format(a_[m], fmt)], textposition="outside",
                                       hovertemplate="%{x}: %{y}<extra></extra>"))
                fig.update_layout(title=label, height=260, margin=dict(l=10, r=10, t=40, b=10),
                                  yaxis=dict(gridcolor="rgba(128,128,128,.15)"), plot_bgcolor="rgba(0,0,0,0)")
                col.plotly_chart(fig, width="stretch")
            st.markdown(f"**Sandbox action receipt** `{rec['action_id']}` · approval `{rec.get('approval_id')}`")
            st.code(json.dumps({"before": rec["before"]["config"], "after": rec["after"]["config"]}, indent=1), language="json")
        else:
            st.error(f"Execution failed: {rec.get('error')}")
        if ver:
            (st.success if ver.get("verified") else st.error)(
                "Independent verification: **" + ("recovered" if ver.get("verified") else "NOT recovered") + "**")
            if ver.get("checks"):
                st.dataframe(pd.DataFrame(ver["checks"]), hide_index=True, width="stretch")

# ----------------------------------------------------------------------------- report
with tab_rep:
    rep = s.get("report")
    if not rep:
        st.caption("The report is generated when the workflow reaches a terminal state.")
    else:
        st.markdown(f"### {STATUS.get(rep['status'], STATUS['unknown'])[0]} {rep['status'].title()}")
        st.markdown(rep["narrative"]["summary"])
        st.markdown(f"**Conclusion:** {rep['narrative']['conclusion']}")
        if rep.get("escalation_reason") and rep["status"] != "resolved":
            st.markdown(f"**Escalation / stop reason:** {rep['escalation_reason']}")
        if rep["narrative"].get("remaining_uncertainty"):
            st.markdown("**Remaining uncertainty**\n" + "\n".join(f"- {x}" for x in rep["narrative"]["remaining_uncertainty"]))
        st.markdown(f"**Tools executed:** {len(rep['tools_executed'])} · **agent time** {rep['agent_seconds']:.1f}s · "
                    f"**approval wait** {rep['approval_wait_seconds']:.0f}s (excluded from agent time)")
        md = (f"# Incident report {rep['incident_id']}\n\nStatus: {rep['status']}\n\n{rep['narrative']['summary']}\n\n"
              f"Conclusion: {rep['narrative']['conclusion']}\n\nReceipt: {json.dumps(rep.get('receipt'), default=str)}\n\n"
              f"Verification: {json.dumps(rep.get('verification'), default=str)}\n\n(Simulated environment.)\n")
        d1, d2 = st.columns(2)
        d1.download_button("Download report (Markdown)", md, f"{rep['incident_id']}_{thread}.md")
        d2.download_button("Download report (JSON)", json.dumps(rep, indent=1, default=str), f"{rep['incident_id']}_{thread}.json")
