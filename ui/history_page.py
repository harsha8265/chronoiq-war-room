"""Incident History: every persisted agent run, its terminal state and its full audit trail."""
import json

import pandas as pd
import streamlit as st

import incident_commander.workflow as W
from incident_commander.simulator import get_simulator

st.markdown("## 🗂 Incident history")
st.caption("Persisted in SQLite: workflow checkpoints, simulator state, approvals, action receipts and the audit trail "
           "survive application restarts.")
sim = get_simulator()
runs = sim.runs()
if not runs:
    st.info("No incidents yet. Start one from the Agentic Incident Commander page.")
    st.stop()
receipts = {}
for r in sim.receipts():
    receipts.setdefault(r["thread_id"], []).append(f"{r['action_type']} ({r['status']})")
df = pd.DataFrame([{"thread": r["thread_id"], "scenario": r["scenario_id"], "status": r["status"], "stage": r["stage"],
                    "started": (r["started_at"] or "")[:19], "tool calls": r["tool_calls"],
                    "agent s": round(r["agent_seconds"] or 0, 1), "approval wait s": round(r["approval_wait_seconds"] or 0, 1),
                    "actions": ", ".join(receipts.get(r["thread_id"], [])) or "none"} for r in runs])
st.dataframe(df, hide_index=True, width="stretch")
pick = st.selectbox("Inspect thread", [r["thread_id"] for r in runs])
c1, c2 = st.columns([1, 1])
with c1:
    if st.button("Open in Incident Commander"):
        st.session_state["thread"] = pick
        st.switch_page("ui/commander_page.py")
with c2:
    snap = W.snapshot(pick)
    st.markdown(f"**Status:** {snap.get('status')} · **awaiting approval:** {snap.get('awaiting_approval')}")
st.markdown("### Audit trail")
st.dataframe(pd.DataFrame([{"time": e["ts"][11:23], "kind": e["kind"], "node": e["node"],
                            "detail": json.dumps(e["detail"], default=str)[:220]} for e in sim.audit_log(pick)]),
             hide_index=True, width="stretch")
