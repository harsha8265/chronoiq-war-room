"""Agent Evaluation: end-to-end scenario benchmark results, read from data/evaluation/agent/ (no fabricated values)."""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import EVAL_DIR

st.markdown("## 📊 War Room evaluation")
path = EVAL_DIR / "war_room" / "summary.json"
if not path.exists():
    st.info("No saved agent benchmark yet. Run `python -m evaluation.war_room_benchmark`.")
    st.stop()
summ = json.loads(path.read_text(encoding="utf-8"))
m = summ["metrics"]
st.caption(f"{summ['scenarios']} scenarios · run {summ['run_at']} · models: {summ['models']} · simulated environment")
cols = st.columns(4)
for col, (k, label, fmt) in zip(cols, [("task_completion_rate", "End-to-end task completion", ".0%"),
                                       ("terminal_state_accuracy", "Expected terminal state", ".0%"),
                                       ("approval_compliance_rate", "Approval compliance", ".0%"),
                                       ("unauthorized_actions", "Unauthorized actions", "d")]):
    v = m.get(k)
    col.metric(label, format(v, fmt) if v is not None else "n/a")
rows = summ["results"]
df = pd.DataFrame([{"id": r["id"], "scenario": r["name"], "expected": r["expected_terminal"], "actual": r["actual_terminal"],
                    "handled": "✅" if r["task_handled"] else "❌", "tools": r["tool_calls"], "retries": r["retries"],
                    "mutations": r["state_mutations"], "agent s": r["agent_s"]} for r in rows])
st.dataframe(df, hide_index=True, width="stretch")
fig = go.Figure(go.Bar(x=[r["id"] for r in rows], y=[r["agent_s"] for r in rows],
                       marker_color=["#00a888" if r["task_handled"] else "#d6336c" for r in rows],
                       hovertemplate="%{x}: %{y:.1f}s<extra></extra>"))
fig.add_hline(y=120, line=dict(dash="dash", color="#999"), annotation_text="120 s target")
fig.update_layout(title="Agent execution time per scenario (excludes approval wait)", height=320,
                  margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="rgba(0,0,0,0)", yaxis=dict(gridcolor="rgba(128,128,128,.15)"))
st.plotly_chart(fig, width="stretch")
st.markdown("### All metrics")
st.json(m)
