"""Incident History: persisted War Room incidents, decisions, simulations, approvals, receipts and audit trail."""
import json

import pandas as pd
import streamlit as st

import incident_commander.war_room as WR
from incident_commander.simulator import get_simulator

st.markdown("## 🗂 Incident history")
st.caption("Persisted in SQLite: workflow checkpoints, digital-twin state, approvals, action receipts and the audit trail "
           "survive application restarts.")
sim = get_simulator()
runs = [r for r in sim.runs() if r["thread_id"].startswith("WR-")]
if not runs:
    st.info("No War Room incidents yet.")
    st.stop()
receipts = {}
for r in sim.receipts():
    receipts.setdefault(r["thread_id"], []).append(f"{r['action_type']} ({r['status']})")
st.dataframe(pd.DataFrame([{"thread": r["thread_id"], "scenario": r["scenario_id"], "status": r["status"],
                            "stage": r["stage"], "started": (r["started_at"] or "")[:19], "tool calls": r["tool_calls"],
                            "agent s": round(r["agent_seconds"] or 0, 1),
                            "approval wait s": round(r["approval_wait_seconds"] or 0, 1),
                            "actions": ", ".join(receipts.get(r["thread_id"], [])) or "none"} for r in runs]),
             hide_index=True, width="stretch")
pick = st.selectbox("Inspect incident", [r["thread_id"] for r in runs])
if st.button("Open in War Room"):
    st.session_state["wr_thread"] = pick
    st.switch_page("ui/war_room_page.py")
snap = WR.snapshot(pick)
if snap.get("simulations"):
    st.markdown("**Simulations**")
    st.dataframe(pd.DataFrame([{"strategy": k, "status": v.get("status"), "recovered": len(v.get("projected_recovered", [])),
                                "remaining": len(v.get("remaining_degraded", [])), "disruption": v.get("disruption_service_steps"),
                                "snapshot": v.get("snapshot_id")} for k, v in snap["simulations"].items()]),
                 hide_index=True, width="stretch")
st.markdown("**Audit trail**")
st.dataframe(pd.DataFrame([{"time": e["ts"][11:23], "kind": e["kind"], "node": e["node"],
                            "detail": json.dumps(e["detail"], default=str)[:220]} for e in sim.audit_log(pick)]),
             hide_index=True, width="stretch")
