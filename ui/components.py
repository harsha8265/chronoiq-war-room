"""Shared War Room UI components. Every colour and number comes from simulator or simulation data."""
from __future__ import annotations

import plotly.graph_objects as go

from digital_twin.topology import DEPENDENCIES, SERVICES

STATUS_COLOR = {"healthy": "#00a888", "degraded": "#f2a600", "critical": "#d6336c"}
STATUS_ICON = {"healthy": "🟢", "degraded": "🟠", "critical": "🔴"}
TERMINAL = {"running": ("🔵", "Running"), "awaiting_approval": ("🟠", "Awaiting approval"), "resolved": ("🟢", "Resolved"),
            "partially_recovered": ("🟡", "Partially recovered"), "escalated": ("🔴", "Escalated"),
            "rejected": ("⚪", "Rejected"), "unknown": ("⚪", "Unknown")}
# fixed layout: dependents on the left, dependencies on the right
POS = {"api-gateway": (0, 2), "auth-service": (1, 3.2), "checkout-service": (1, 1.6), "inventory-service": (2, 2.6),
       "payment-service": (2, 1.2), "order-queue": (2.9, 0.4), "orders-db": (3.2, 2.0), "payflow-gateway": (3.2, 1.0)}


def topology_figure(health: dict[str, dict], title: str, highlight: set[str] | None = None, height: int = 360) -> go.Figure:
    highlight = highlight or set()
    fig = go.Figure()
    for a, b in DEPENDENCIES:   # arrow from dependent to dependency ("A depends on B")
        (x0, y0), (x1, y1) = POS[a], POS[b]
        fig.add_annotation(x=x1, y=y1, ax=x0, ay=y0, xref="x", yref="y", axref="x", ayref="y", showarrow=True,
                           arrowhead=2, arrowsize=1, arrowwidth=1.4, arrowcolor="rgba(120,120,120,.55)", standoff=16,
                           startstandoff=16)
    for status, color in STATUS_COLOR.items():
        names = [s for s in SERVICES if health[s]["status"] == status]
        if not names:
            continue
        fig.add_trace(go.Scatter(
            x=[POS[s][0] for s in names], y=[POS[s][1] for s in names], mode="markers+text", name=status,
            text=[s for s in names], textposition="bottom center",
            marker=dict(size=[30 if s in highlight else 24 for s in names], color=color,
                        line=dict(width=[4 if s in highlight else 2 for s in names],
                                  color=["#191919" if s in highlight else "white" for s in names])),
            customdata=[[health[s]["error_rate"], health[s]["p95_latency_ms"], health[s]["db_conn_util"],
                         health[s]["queue_backlog"], SERVICES[s]["type"]] for s in names],
            hovertemplate="<b>%{text}</b> (%{customdata[4]})<br>error %{customdata[0]:.1%}<br>p95 %{customdata[1]:,.0f} ms"
                          "<br>DB util %{customdata[2]:.0%}<br>queue backlog %{customdata[3]:,}<extra>" + status + "</extra>"))
    fig.update_layout(title=dict(text=title, font=dict(size=14)), height=height, margin=dict(l=10, r=10, t=36, b=10),
                      xaxis=dict(visible=False, range=[-0.4, 3.7]), yaxis=dict(visible=False, range=[0, 3.7]),
                      plot_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=-0.05))
    return fig


def counts(health: dict[str, dict]) -> dict[str, int]:
    out = {"healthy": 0, "degraded": 0, "critical": 0}
    for h in health.values():
        out[h["status"]] += 1
    return out
