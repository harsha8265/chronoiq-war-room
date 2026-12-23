"""Strategy Arena: competing remediation strategies, isolated what-if simulations and projected topologies.
Viewing a projection never touches the active digital twin."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import incident_commander.war_room as WR
from digital_twin.topology import SERVICES
from incident_commander.simulator import get_simulator
from ui.components import STATUS_COLOR, topology_figure

st.markdown("## ♟️ Strategy Arena")
st.caption("Simulate before you execute. Every candidate is simulated on the same immutable snapshot of the infrastructure; "
           "projections come from a simplified synthetic model and are not guarantees.")
thread = st.session_state.get("wr_thread")
if not thread:
    st.info("Start or open an incident on the **War Room** page first.")
    st.stop()
s = WR.snapshot(thread)
if not s.get("strategies"):
    st.info("No strategies yet for this incident (still investigating, or escalated before planning).")
    st.stop()
sims, comp = s.get("simulations", {}), s.get("comparison") or {}
rec = comp.get("recommended")
st.caption(f"Snapshot `{s['snapshot']['snapshot_id']}` · infra version `{s['snapshot']['infra_version']}` · plan v{s['plan_version']} "
           f"· ranking criteria: {' → '.join(comp.get('criteria', []))}")

rank_of = {r["strategy_id"]: r for r in comp.get("rows", [])}
rows = []
for x in s["strategies"]:
    r, v = rank_of.get(x["strategy_id"], {}), sims.get(x["strategy_id"], {})
    rows.append({"rank": r.get("rank") or "–", "strategy": f"{x['strategy_id']} {'⭐' if x['strategy_id'] == rec else ''}",
                 "name": x["name"], "action": x["action_type"] + " " + ", ".join(f"{k}={v}" for k, v in x["params"].items()
                                                                       if k != "service") + f" @ {x['params'].get('service')}",
                 "eligible": "yes" if x["eligible"] else "NO: " + "; ".join(x["violations"])[:80],
                 "recovered": f"{len(v.get('projected_recovered', []))}/{len(v.get('affected_at_baseline', []))}" if v.get("status") == "completed" else "–",
                 "remaining unhealthy": len(v.get("remaining_degraded", [])) if v.get("status") == "completed" else "–",
                 "disruption (service-steps)": v.get("disruption_service_steps", "–"),
                 "recovery steps": v.get("recovery_steps") or ("never" if v.get("status") == "completed" else "–"),
                 "blast radius": len(v.get("blast_radius", [])) if v else "–"})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
st.caption("Recovered = affected services (at the snapshot) that are healthy at the end of the simulation horizon, out of all "
           "affected services. Disruption = number of (service, step) pairs worse than the snapshot during the horizon.")

completed = [x for x in s["strategies"] if sims.get(x["strategy_id"], {}).get("status") == "completed"]
if completed:
    fig = go.Figure()
    for metric, color, label in (("recovered", "#00a888", "services recovered"), ("remaining", "#d6336c", "remaining unhealthy"),
                                 ("disruption", "#f2a600", "disruption service-steps")):
        vals = [len(sims[x["strategy_id"]]["projected_recovered"]) if metric == "recovered" else
                len(sims[x["strategy_id"]]["remaining_degraded"]) if metric == "remaining" else
                sims[x["strategy_id"]]["disruption_service_steps"] for x in completed]
        fig.add_trace(go.Bar(name=label, x=[x["strategy_id"] for x in completed], y=vals, marker_color=color,
                             hovertemplate="%{x}: %{y}<extra>" + label + "</extra>"))
    fig.update_layout(barmode="group", height=300, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="rgba(0,0,0,0)",
                      yaxis=dict(gridcolor="rgba(128,128,128,.15)"), legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig, width="stretch")

if comp.get("tradeoffs"):
    st.markdown("**Trade-offs:** " + " · ".join(comp["tradeoffs"]))
if s.get("critic"):
    st.info(f"⚖️ **Risk & critic agent:** {s['critic']['summary']}")

st.markdown("### What-if view")
pick = st.selectbox("Projected outcome for strategy", [x["strategy_id"] for x in completed],
                    format_func=lambda k: f"{k} · {next(x['name'] for x in s['strategies'] if x['strategy_id'] == k)}"
                    + (" ⭐" if k == rec else "")) if completed else None
if pick:
    v = sims[pick]
    full = lambda m: {svc: {**{"error_rate": 0.0, "p95_latency_ms": 0, "db_conn_util": 0.0, "queue_backlog": 0}, **m[svc]}
                      for svc in SERVICES}
    a, b, c = st.columns(3)
    a.plotly_chart(topology_figure(full(v["initial_metrics"]), "Snapshot (before)", height=300), width="stretch")
    b.plotly_chart(topology_figure(full(v["projected_metrics"]), f"Projected after {pick} (simulation)",
                                   set(v["blast_radius"]), height=300), width="stretch")
    live = get_simulator().state(s["incident_key"])["health"]
    c.plotly_chart(topology_figure(live, "Active infrastructure (actual, now)", height=300), width="stretch")
    st.caption(f"Bold rings = potential blast radius of {pick}. Step-by-step simulated status:")
    st.dataframe(pd.DataFrame(v["timeline"], index=[f"step {i + 1}" for i in range(len(v["timeline"]))]), width="stretch")
    st.caption("Assumptions: " + "; ".join(v["assumptions"]) + ". Limitations: " + "; ".join(v["limitations"]) + ".")
