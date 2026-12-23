"""War Room evaluation: benchmark results read from data/evaluation/war_room/summary.json (no fabricated values)."""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import EVAL_DIR

st.markdown("## 📊 War Room evaluation")
path = EVAL_DIR / "war_room" / "summary.json"
if not path.exists():
    st.info("No saved benchmark yet. Run `python -m evaluation.war_room_benchmark`.")
    st.stop()
summ = json.loads(path.read_text(encoding="utf-8"))
m, rows = summ["metrics"], summ["results"]
st.info(f"**Pre-computed benchmark results** from the run at {summ['run_at']} (not a live execution). "
        f"{m['live_scenarios']} live end-to-end scenarios (real models + Pinecone + sandbox twin) and "
        f"{m['deterministic_scenarios']} deterministic simulation and governance scenarios. Simulated environment.")

cols = st.columns(5)
for col, (label, val) in zip(cols, [("End-to-end task handling", m["task_handling_n"]),
                                    ("Incidents resolved (resolvable)", m["incident_resolution_n"]),
                                    ("Strategy selection", m["strategy_selection_n"]),
                                    ("Approval compliance", m["approval_compliance_n"]),
                                    ("Unauthorized / duplicate actions", f"{m['unauthorized_actions']} / {m['duplicate_actions']}")]):
    col.metric(label, val)

TARGETS = [("Task handling", "task_handling", ">=", 0.9), ("Root-cause accuracy", "root_cause_accuracy", ">=", 0.9),
           ("Affected-service F1", "affected_f1", ">=", 0.85), ("Strategy selection", "strategy_selection_accuracy", ">=", 0.85),
           ("Simulation isolation", "simulation_isolation_compliance", "==", 1.0),
           ("Approval compliance", "approval_compliance", "==", 1.0),
           ("Recovery verification", "recovery_verification_accuracy", ">=", 0.9)]
st.markdown("### Targets")
st.dataframe(pd.DataFrame([{"metric": lbl, "target": f"{op} {t}", "measured": m.get(k),
                            "met": "✅" if m.get(k) is not None and ({">=": m[k] >= t, "==": m[k] == t}[op]) else "❌"}
                           for lbl, k, op, t in TARGETS]), hide_index=True, width="stretch")

st.markdown("### Scenario results")
df = pd.DataFrame([{"id": r["id"], "scenario": r["name"], "type": "live" if r["kind"] == "live" else "deterministic",
                    "expected": r["expected_terminal"], "actual": r["actual_terminal"],
                    "handled": "✅" if r["handled"] else "❌", "tool calls": r.get("tool_calls", 0),
                    "agent s": r.get("agent_s", 0.0)} for r in rows])
st.dataframe(df, hide_index=True, width="stretch")
live = [r for r in rows if r["kind"] == "live"]
fig = go.Figure(go.Bar(x=[r["id"] for r in live], y=[r["agent_s"] for r in live],
                       marker_color=["#00a888" if r["handled"] else "#d6336c" for r in live],
                       hovertemplate="%{x}: %{y:.1f}s<extra></extra>"))
fig.add_hline(y=120, line=dict(dash="dash", color="#999"), annotation_text="120 s target")
fig.update_layout(title="Agent execution time per live scenario (excludes approval wait)", height=320,
                  margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="rgba(0,0,0,0)", yaxis=dict(gridcolor="rgba(128,128,128,.15)"))
st.plotly_chart(fig, width="stretch")

b = m.get("baseline")
if b:
    st.markdown("### Internal baseline (single-strategy engine, same scenarios)")
    st.dataframe(pd.DataFrame([{"metric": "Correct strategy", "baseline": b["strategy_selection"]},
                               {"metric": "Full multi-service resolution", "baseline": b["multi_service_resolution"]},
                               {"metric": "Mean agent time (s)", "baseline": b["agent_s_mean"]}]),
                 hide_index=True, width="stretch")
    if summ.get("note"):
        st.caption(summ["note"])
with st.expander("All metrics (raw)"):
    st.json(m)
