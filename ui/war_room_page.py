"""ChronoIQ War Room: incident control, live topology, multi-agent activity, approval center, recovery and report."""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import incident_commander.war_room as WR
from digital_twin.topology import SERVICES
from incident_commander.simulator import SCENARIOS, get_simulator
from ui.components import STATUS_COLOR, STATUS_ICON, TERMINAL, counts, topology_figure

FAILURES = {
    "None": None,
    "Transient monitoring timeout (1 failure, then OK)": {"inspect_infrastructure": {"mode": "transient", "count": 1}},
    "Transient simulation failure (1 failure, then OK)": {"simulate_remediation_strategy": {"mode": "transient", "count": 1}},
    "Permanent monitoring failure": {"inspect_infrastructure": {"mode": "permanent"}},
    "Evidence search unavailable": {"search_incident_evidence": {"mode": "permanent"}},
    "Remediation execution failure": {"execute_approved_remediation": {"mode": "transient", "count": 1}},
}
OBJECTIVE = ("Investigate this production incident, identify affected services, compare remediation strategies and "
             "recommend the safest effective resolution. Request my approval before making changes.")

st.markdown("""<style>.block-container{padding-top:1.2rem;max-width:1500px}
.wr-sim{background:#fff8e6;border:1px solid #f2c063;border-radius:8px;padding:6px 12px;font-size:.85rem}
.wr-card{border:1px solid rgba(128,128,128,.25);border-radius:10px;padding:10px 14px;margin-bottom:8px}</style>""",
            unsafe_allow_html=True)
st.markdown("## 🛰️ ChronoIQ War Room")
st.caption("Investigate. Simulate. Decide. Execute. Verify.  ·  Multi-agent digital twin intelligence for incident response")
st.markdown('<div class="wr-sim">⚠️ <b>Simplified synthetic digital twin.</b> Services, metrics, simulations and remediation '
            'run in a local rule-based simulator. No real infrastructure is accessed.</div>', unsafe_allow_html=True)
sim = get_simulator()

# ----------------------------------------------------------------------------- control panel
with st.sidebar:
    st.header("Incident control")
    scen = st.selectbox("Incident scenario", list(SCENARIOS),
                        format_func=lambda k: f"{SCENARIOS[k]['incident_id']} · {SCENARIOS[k]['title']}")
    fail = st.selectbox("Failure injection", list(FAILURES))
    objective = st.text_area("Objective", OBJECTIVE, height=110)
    if st.button("▶ Start War Room", type="primary", width="stretch"):
        with st.status("Agents investigating… (live tools: Pinecone, models, digital twin)", expanded=False) as box:
            try:
                snap = WR.start(scen, objective, FAILURES[fail])
                st.session_state["wr_thread"] = snap["thread_id"]
                box.update(label=f"Paused or finished: {TERMINAL.get(snap['status'], TERMINAL['unknown'])[1]}", state="complete")
            except Exception as e:
                box.update(label="Run failed", state="error")
                st.error(f"{type(e).__name__}: {e}")
    st.divider()
    runs = [r for r in sim.runs() if r["thread_id"].startswith("WR-")]
    if runs:
        ids = [r["thread_id"] for r in runs]
        cur = st.session_state.get("wr_thread")
        pick = st.selectbox("Open persisted incident", ids, index=ids.index(cur) if cur in ids else 0,
                            format_func=lambda t: next(f"{t} · {r['scenario_id']} · {r['status']}" for r in runs if r["thread_id"] == t))
        if st.button("Open", width="stretch"):
            st.session_state["wr_thread"] = pick

thread = st.session_state.get("wr_thread")
if not thread:
    st.info("Choose an incident scenario and press **Start War Room**, or open a persisted incident. Incidents survive restarts.")
    st.stop()
s = WR.snapshot(thread)
if not s.get("incident_key"):
    st.warning("No persisted state for this incident yet.")
    st.stop()
live = sim.state(s["incident_key"])
health = live["health"]
c = counts(health)
crit_bad = [x for x in SERVICES if SERVICES[x]["critical"] and health[x]["status"] == "critical"]
severity = "SEV-1" if crit_bad else ("SEV-2" if c["degraded"] + c["critical"] else "Normal")

# ----------------------------------------------------------------------------- overview
icon, label = TERMINAL.get(s["status"], TERMINAL["unknown"])
banner = {"resolved": st.success, "partially_recovered": st.warning, "escalated": st.error, "rejected": st.info,
          "awaiting_approval": st.warning}.get(s["status"], st.info)
banner(f"{icon} **Workflow: {label}**" + (f" · {s['escalation_reason']}" if s.get("escalation_reason") and
                                          s["status"] in ("escalated", "partially_recovered") else ""))
m = st.columns(6)
m[0].metric("Severity (live)", severity)
m[1].metric("🟢 Healthy", c["healthy"])
m[2].metric("🟠 Degraded", c["degraded"])
m[3].metric("🔴 Critical", c["critical"])
m[4].metric("Agent time", f"{s.get('agent_s', 0):.0f}s")
m[5].metric("Model calls", (s.get("usage") or {}).get("model_calls", 0))
st.caption(f"Incident {s['incident_id']} · {s['title']} · thread `{thread}` · stage `{s.get('stage')}` · simulated time {s['now']} "
           f"· infra version `{WR.WT.state_hash(live['config'], live.get('conditions', {}))}`")

left, right = st.columns([3, 2])
with left:
    origins = set((s.get("impact") or {}).get("probable_origins", []))
    st.plotly_chart(topology_figure(health, "Active infrastructure (live digital twin) · bold ring = probable origin", origins),
                    width="stretch")
with right:
    imp = s.get("impact") or {}
    if imp:
        st.markdown("**Impact analysis** (deterministic, from topology + live health)")
        st.markdown(f"- Probable origin: **{', '.join(imp['probable_origins']) or '–'}**\n"
                    f"- Indirectly affected: {', '.join(imp['indirectly_affected']) or '–'}\n"
                    f"- Potentially exposed: {', '.join(imp['potentially_affected']) or '–'}\n"
                    f"- Unaffected: {', '.join(imp['unaffected']) or '–'}")
        if imp.get("critical_paths"):
            st.caption("Failure paths: " + " · ".join(imp["critical_paths"][:4]))
    if s.get("conflicts"):
        st.warning("**Conflicting findings**\n" + "\n".join(f"- {x}" for x in s["conflicts"]))

tabs = st.tabs(["Agent activity", "Verified diagnosis", "Approval center", "Recovery", "Evidence", "Report"])

# ----------------------------------------------------------------------------- agent activity
AGENT_NAME = {"investigator": "Investigator agent", "sre": "SRE agent", "impact": "Impact analysis agent"}
AGENT_ICON = {"commander": "🧭", "investigator": "🔎", "sre": "🛠️", "impact": "🕸️", "strategist": "♟️", "critic": "⚖️",
              "recovery": "✅", "consolidate": "⚠️"}
with tabs[0]:
    fcols = st.columns(3)
    for col, agent in zip(fcols, ("investigator", "sre", "impact")):
        f = (s.get("findings") or {}).get(agent)
        col.markdown(f"<div class='wr-card'><b>{AGENT_ICON[agent]} {AGENT_NAME[agent]}</b><br>"
                     f"<span style='font-size:.85rem'>{(f or {}).get('summary', 'not assigned yet')[:420]}</span></div>",
                     unsafe_allow_html=True)
    st.markdown("**Activity feed** (from the persistent audit trail)")
    for e in sim.audit_log(thread):
        d, ts = e["detail"], e["ts"][11:19]
        if e["kind"] == "decision":
            asg = ", ".join(a["agent"] for a in d.get("assignments", []))
            st.markdown(f"`{ts}` 🧭 **Commander** ({d['source']}): {d['action'].replace('_', ' ')}"
                        + (f" → {asg}" if asg else "") + f"  \n<span style='color:#555'>{d['rationale']}</span>", unsafe_allow_html=True)
        elif e["kind"] == "tool_call":
            st.markdown(f"`{ts}` {'✅' if d.get('ok') else '❌'} `{e['node']}` · {d.get('duration_s', 0):.2f}s"
                        + (f" · <span style='color:#d6336c'>{d.get('error')}</span>" if d.get("error") else ""), unsafe_allow_html=True)
        elif e["kind"] == "agent_finding":
            st.markdown(f"`{ts}` {AGENT_ICON.get(e['node'], '•')} **{e['node'].title()} finding** {'✅' if d.get('ok') else '❌'}")
        elif e["kind"] in ("strategies", "simulations", "ranking", "critic", "conflict", "stale_state", "verification",
                           "approval_requested", "approval_decision", "escalated", "terminal"):
            txt = {"strategies": lambda: f"♟️ **Strategist** proposed {len(d['strategies'])} strategies (v{d['plan_version']})",
                   "simulations": lambda: f"🧪 Simulated {len(d['results'])} strategies on snapshot `{d['snapshot_id']}` in {d['ms']} ms",
                   "ranking": lambda: f"📊 Ranking → recommended **{d['recommended']}**",
                   "critic": lambda: f"⚖️ **Critic** {'agrees' if d['agrees_with_ranking'] else 'disagrees'}",
                   "conflict": lambda: f"⚠️ Conflict: {d['conflict']}",
                   "stale_state": lambda: f"⛔ Stale approval blocked: {d['error'][:140]}",
                   "verification": lambda: f"✅ **Recovery agent**: {d['outcome']}",
                   "approval_requested": lambda: f"👤 Awaiting human approval (recommended {d.get('recommended')})",
                   "approval_decision": lambda: f"👤 Human decision: **{d['decision']}** {d.get('strategy_id') or ''}",
                   "escalated": lambda: f"🏁 Escalated: {d['reason'][:160]}",
                   "terminal": lambda: f"🏁 Terminal: **{d['status']}**"}[e["kind"]]()
            st.markdown(f"`{ts}` {txt}")
        elif e["kind"] == "retry":
            st.markdown(f"`{ts}` 🔁 retry {d.get('attempt')} of `{d.get('tool')}`")

# ----------------------------------------------------------------------------- verified diagnosis
with tabs[1]:
    dg = s.get("diagnosis") or {}
    if not dg:
        st.caption("The diagnosis is verified after the investigation and before any strategy is generated.")
    else:
        badge = {"verified": st.success, "unresolved": st.warning}.get(dg["status"], st.error)
        cov = "n/a" if dg.get("coverage") is None else f"{dg['coverage']:.0%}"
        faith = "n/a" if dg.get("faithfulness") is None else f"{dg['faithfulness']:.0%}"
        badge(f"**Diagnosis {dg['status']}** · cutoff {dg.get('cutoff')} · material-fact coverage {cov} · claims supported "
              f"{faith} · revisions {dg.get('revisions', 0)}" + (f" · {dg['reason']}" if dg.get("reason") else ""))
        st.caption("Faithfulness (every claim supported) and completeness (every material finding addressed) are checked "
                   "separately. Citations, timing and corrections are checked in code; a valid citation is not proof.")
        for c in dg.get("blocking_claims", []):
            st.error(f"**Material claim contradicted** ({c['claim_id']}): {c['text']} · {c['reason']}")
        for c in dg.get("advisory_contradictions", []):
            st.warning(f"Immaterial claim contradicted, not blocking ({c['claim_id']}): {c['text']} · {c['reason']}")
        if dg.get("answer"):
            st.markdown("**Verified answer**")
            st.markdown(dg["answer"])
        if dg.get("claims"):
            st.markdown("**Atomic claims**")
            st.dataframe(pd.DataFrame([{"id": c["claim_id"], "status": c["status"], "type": c["classification"],
                                        "claim": c["text"], "supporting": ", ".join(c["supporting_evidence"]),
                                        "contradicting": ", ".join(c["contradicting_evidence"]),
                                        "observed": ", ".join(t[11:16] for t in c["observed_times"]),
                                        "superseded by": ", ".join(c["superseded_by"])} for c in dg["claims"]]),
                         hide_index=True, width="stretch")
        if dg.get("findings"):
            st.markdown("**Material findings** (derived from the question and evidence only)")
            for f in dg["findings"]:
                st.markdown(f"- {'✅' if f['status'] == 'addressed' else '⚠️'} `{f['status']}` {f['finding']}")
        for c in dg.get("corrections", []):
            st.info(f"**Correction in scope:** {c['correction_doc']} (observed {c['correction_observed'][11:16]}) corrects "
                    f"{c['superseded_doc']} (observed {(c['superseded_observed'] or '')[11:16]}).")
        if dg.get("correction_explanation"):
            st.markdown("**What changed:** " + dg["correction_explanation"])
        for h in s.get("diagnosis_history", []):
            with st.expander(f"Earlier diagnosis (cutoff {h.get('cutoff')}, status {h.get('status')}) · kept for provenance"):
                st.markdown(h.get("answer") or "–")

# ----------------------------------------------------------------------------- approval center
with tabs[2]:
    comp = s.get("comparison") or {}
    if s.get("awaiting_approval"):
        rec = comp.get("recommended")
        for ra in s.get("reassessments") or []:
            st.error(f"🔄 **Plan revised after an infrastructure change** (v{ra['plan_version']} → v{ra['plan_version'] + 1}; "
                     f"`{ra['from_infra_version']}` → `{ra['to_infra_version']}`). Changes: {'; '.join(ra['changes']) or '–'}. "
                     f"Newly unhealthy: {', '.join(ra['newly_unhealthy']) or 'none'}. Previous simulations discarded as stale; "
                     f"strategies re-planned and re-simulated; fresh approval required.")
        live_v = WR.WT.state_hash(live["config"], live.get("conditions", {}))
        if live_v != s["snapshot"]["infra_version"]:
            st.error("⚠️ **Live infrastructure has changed since these strategies were simulated.** Approving now will be "
                     "refused at execution as stale, and the War Room will reassess, re-plan and re-simulate.")
        if comp.get("restricted"):
            st.error(f"🛑 **No recommendation:** {comp['restricted']}. You may still authorize a strategy explicitly.")
        if live.get("now") != s.get("now"):
            st.error(f"⚠️ **New evidence is observable** (knowledge cutoff {s['now']} → {live['now']}). Approving now will be "
                     "refused at execution: the diagnosis will be re-verified and strategies re-planned.")
        st.warning(f"**Awaiting your decision.** Nothing has been executed. Live infra version "
                   f"`{WR.WT.state_hash(live['config'], live.get('conditions', {}))}`; plan simulated on "
                   f"`{s['snapshot']['infra_version']}` (snapshot `{s['snapshot']['snapshot_id']}`).")
        eligible = [r["strategy_id"] for r in comp["rows"] if r["status"] == "eligible"]
        names = {x["strategy_id"]: x["name"] for x in s["strategies"]}
        choice = st.radio("Strategy to authorize", eligible, index=eligible.index(rec) if rec in eligible else 0,
                          format_func=lambda k, rec=rec, names=names: f"{k} · {names[k]}" + ("  ⭐ recommended" if k == rec else ""),
                          key=f"strategy_{thread}_v{s['plan_version']}")
        sel = next(x for x in s["strategies"] if x["strategy_id"] == choice)
        simr = s["simulations"][choice]
        a, b = st.columns([3, 2])
        with a:
            st.markdown(f"**Exact action to authorize**")
            st.code(json.dumps({"strategy_id": choice, "action_type": sel["action_type"], "params": sel["params"],
                                "runbook": sel["runbook_id"], "plan_version": s["plan_version"],
                                "infra_version": s["snapshot"]["infra_version"]}, indent=2), language="json")
            st.markdown(f"**Leading hypothesis:** {s.get('leading_hypothesis') or '–'}")
            st.markdown("**Supporting evidence:** " + (", ".join(sel.get("supporting_evidence") or []) or "–"))
        with b:
            st.markdown(f"**Simulated outcome** (projected, not guaranteed)\n"
                        f"- Recovers {len(simr['projected_recovered'])}/{len(simr['affected_at_baseline'])} affected services\n"
                        f"- Remaining unhealthy: {', '.join(simr['remaining_degraded']) or 'none'}\n"
                        f"- Newly disrupted during action: {', '.join(simr['newly_disrupted']) or 'none'}\n"
                        f"- Potential blast radius: {', '.join(simr['blast_radius'])}\n"
                        f"- Recovery steps: {simr['recovery_steps'] if simr['recovery_steps'] else 'does not recover within horizon'}")
            st.markdown("**Risks**\n" + "\n".join(f"- {x}" for x in sel.get("risks") or ["–"]))
            st.markdown("**Verification criteria:** `" + json.dumps(sel.get("verification")) + "`")
            crit = s.get("critic") or {}
            if crit:
                served = [c for c in (s.get("usage") or {}).get("calls", []) if c["node"] == "wr_critic"]
                ok = next((c for c in reversed(served) if c["ok"]), None)
                who = (f" ({ok['provider']} · {ok['model']})" if ok else
                       " (no model succeeded: deterministic fallback text)" if served else "")
                st.info(f"**Independent critic{who}:** {crit['summary']}" + ("".join(f"\n- {x}" for x in crit.get("concerns", []))))
                skipped = [c for c in served if not c["ok"]]
                if skipped:
                    st.caption("Critic route: " + " · ".join(f"{c['provider']}:{c['model']} → {c['error'][:60]}" for c in skipped))
        with st.expander("🧪 Scenario control: change the infrastructure while this approval is pending (failure injection)"):
            st.caption("Clearly labelled test control. It changes the simulated sandbox, as if a new fault or another "
                       "engineer's change happened during the approval wait.")
            c1, c2 = st.columns(2)
            if c1.button("Inject: payment processor (PayFlow) outage", width="stretch"):
                sim.external_condition(s["incident_key"], "payflow_outage", True)
                st.rerun()
            if c2.button("Inject: another engineer sets checkout pool to 40", width="stretch"):
                sim.external_change(s["incident_key"], "checkout-service", "db.pool.max_size", 40)
                st.rerun()
            nxt = st.text_input("New evidence arrives: move the knowledge cutoff to", "2026-12-15T11:45:00Z")
            if st.button("Inject: new evidence becomes observable (knowledge cutoff)", width="stretch"):
                try:
                    sim.advance_knowledge(s["incident_key"], nxt)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        approver = st.text_input("Approver", "sre-on-call")
        comment = st.text_input("Comment (required for revision)", "")
        b1, b2, b3 = st.columns(3)
        if b1.button(f"✅ Approve {choice}", type="primary", width="stretch"):
            with st.spinner("Resuming the persisted workflow…"):
                WR.resume(thread, "approve", choice, approver, comment)
            st.rerun()
        if b2.button("⛔ Reject all strategies", width="stretch"):
            WR.resume(thread, "reject", approver=approver, comment=comment)
            st.rerun()
        if b3.button("✏️ Request revised strategies", width="stretch"):
            if not comment.strip():
                st.error("Add a comment describing the revision.")
            else:
                with st.spinner("Re-planning and re-simulating…"):
                    WR.resume(thread, "revise", approver=approver, comment=comment)
                st.rerun()
    elif (s.get("approval") or {}).get("status") not in (None, "none"):
        ap = s["approval"]
        st.success(f"Decision: **{ap['status']}** by {ap.get('approver')}" +
                   (f" · strategy `{ap.get('strategy_id')}` · approval `{ap.get('approval_id')}` · infra `{ap.get('infra_version')}`"
                    if ap.get("approval_id") else "") +
                   (" · overrode the recommendation" if ap.get("overrode_recommendation") else ""))
    else:
        st.caption("No strategy awaiting approval.")

# ----------------------------------------------------------------------------- recovery
with tabs[3]:
    rec, ver = s.get("receipt"), s.get("verification")
    if not rec:
        st.caption("No remediation executed yet.")
    else:
        if rec.get("status") == "executed":
            sid = rec["strategy_id"]
            projected = s["simulations"][sid]["projected_metrics"]
            initial = s["simulations"][sid]["initial_metrics"]
            affected = s["simulations"][sid]["affected_at_baseline"]
            rows = []
            for svc in affected:
                for tag, src in (("initial", initial), ("projected", projected), ("actual", health)):
                    rows.append({"service": svc, "stage": tag, "error_rate": src[svc]["error_rate"], "status": src[svc]["status"]})
            df = pd.DataFrame(rows)
            fig = go.Figure()
            for tag, color in (("initial", "#d6336c"), ("projected", "#257de0"), ("actual", "#00a888")):
                d = df[df.stage == tag]
                fig.add_trace(go.Bar(name=tag, x=d.service, y=d.error_rate, marker_color=color,
                                     hovertemplate="%{x}<br>" + tag + " error %{y:.1%}<extra></extra>"))
            fig.update_layout(barmode="group", height=300, title="Error rate: initial vs simulated projection vs actual",
                              yaxis=dict(tickformat=".0%", gridcolor="rgba(128,128,128,.15)"), plot_bgcolor="rgba(0,0,0,0)",
                              margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=-0.2))
            st.plotly_chart(fig, width="stretch")
            diff = pd.DataFrame([{"service": svc, "initial": f"{initial[svc]['status']} · {initial[svc]['error_rate']:.1%}",
                                  "projected": f"{projected[svc]['status']} · {projected[svc]['error_rate']:.1%}",
                                  "actual": f"{health[svc]['status']} · {health[svc]['error_rate']:.1%}",
                                  "status matches": projected[svc]["status"] == health[svc]["status"],
                                  "error-rate gap (actual − projected)": f"{health[svc]['error_rate'] - projected[svc]['error_rate']:+.2%}"}
                                 for svc in affected])
            st.dataframe(diff, hide_index=True, width="stretch")
            st.caption("The projection and the sandbox execution use the same rule engine, so agreement here checks the "
                       "workflow's consistency (right action, right state, nothing changed in between). It does **not** "
                       "validate how a real production system would behave.")
            st.markdown(f"**Sandbox action receipt** `{rec['action_id']}` · strategy `{sid}` · approval `{rec.get('approval_id')}`")
            st.code(json.dumps({"config_before": rec["before"]["config"].get(s["selected_strategy"]["params"]["service"]),
                                "config_after": rec["after"]["config"].get(s["selected_strategy"]["params"]["service"])}, indent=1),
                    language="json")
        else:
            st.error(f"Execution failed: {rec.get('error')}")
        if ver:
            outcome = ver.get("outcome")
            (st.success if outcome == "recovered" else st.warning if outcome == "partial" else st.error)(
                f"Independent verification: **{outcome}** · recovered {ver.get('recovered_services')} · remaining "
                f"{ver.get('remaining_unhealthy')} · projection matched actual: {ver.get('projection_agreement')}")
            if ver.get("external_outside_control"):
                st.caption(f"Outside our control (external): {ver['external_outside_control']}")
            if ver.get("checks"):
                st.dataframe(pd.DataFrame(ver["checks"]).astype({"value": str}) if "value" in pd.DataFrame(ver["checks"]) else pd.DataFrame(ver["checks"]), hide_index=True, width="stretch")

# ----------------------------------------------------------------------------- evidence
with tabs[4]:
    ev = s.get("evidence") or {}
    if not ev:
        st.caption("No historical evidence gathered in this incident. Use **Evidence Explorer** for the full temporal investigation.")
    else:
        if any("rrf-only" in e.get("methods", []) for e in ev.get("evidence", [])):
            st.info("Reranker unavailable for this search; evidence ordered by dense + sparse rank fusion.")
        st.markdown(f"**Answer (evidence up to {ev['observation_cutoff']}):** {ev['answer']}")
        badge = {"Strongly supported": "🟢", "Partially supported": "🟡", "Contradicted": "🔴", "Insufficient evidence": "⚪"}
        for h in ev.get("hypotheses", []):
            st.markdown(f"{badge.get(h['status'], '')} **{h['status']}**: {h['statement']}")
        st.dataframe(pd.DataFrame([{"id": e["label"], "source": e["source"], "retrieved by": ", ".join(e["methods"]),
                                    "text": e["text"][:150]} for e in ev["evidence"]]), hide_index=True, width="stretch")

# ----------------------------------------------------------------------------- report
with tabs[5]:
    rep = s.get("report")
    if not rep:
        st.caption("The report is produced when the incident reaches a terminal state.")
    else:
        i2, l2 = TERMINAL.get(rep["status"], TERMINAL["unknown"])
        st.markdown(f"### {i2} {l2}")
        st.markdown(rep["narrative"]["summary"])
        st.markdown(f"**Conclusion:** {rep['narrative']['conclusion']}")
        for u in rep["narrative"].get("remaining_uncertainty", []):
            st.markdown(f"- {u}")
        st.caption(f"Agent time {rep['agent_seconds']:.1f}s (excludes {rep['approval_wait_seconds']:.0f}s approval wait) · "
                   f"simulation {rep['simulation_ms']:.0f} ms · simulated environment")
        st.download_button("Download report (JSON)", json.dumps(rep, indent=1, default=str), f"{rep['incident_id']}_{thread}.json")
