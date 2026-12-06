"""Plotly charts with a consistent look."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

import plotly.graph_objects as go

COLORS = [
    "#111111",
    "#4A4A4A",
    "#7A7A7A",
    "#A3A3A3",
    "#C7C7C7",
    "#333333",
    "#666666",
    "#999999",
]


def _amount(value) -> float:
    if value is None or value == "":
        return 0.0
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return 0.0


def _layout(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        colorway=COLORS,
        height=height,
        margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=-0.25, x=0),
        font=dict(family="Segoe UI, Arial, sans-serif", size=13, color="#111111"),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        separators=", ",
    )
    fig.update_xaxes(
        gridcolor="#E5E5E5",
        linecolor="#D9D9D9",
        zerolinecolor="#D9D9D9",
        tickfont=dict(color="#4D4D4D"),
        title_font=dict(color="#111111"),
    )
    fig.update_yaxes(
        gridcolor="#E5E5E5",
        linecolor="#D9D9D9",
        zerolinecolor="#D9D9D9",
        tickfont=dict(color="#4D4D4D"),
        title_font=dict(color="#111111"),
    )
    return fig


def category_pie(rows: list[dict]) -> go.Figure:
    rows = [row for row in rows if _amount(row.get("total")) > 0]
    labels = [row["category"] for row in rows]
    values = [_amount(row["total"]) for row in rows]
    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.45,
                textinfo="none",
                hovertemplate="%{label}<br>%{value:,.2f} ₽ (%{percent})<extra></extra>",
                marker=dict(colors=COLORS, line=dict(color="#FFFFFF", width=2)),
            )
        ]
    )
    return _layout(fig)


def monthly_bar(rows: list[dict]) -> go.Figure:
    fig = go.Figure(
        data=[
            go.Bar(
                x=[row["label"] for row in rows],
                y=[_amount(row["total"]) for row in rows],
                marker_color="#111111",
                hovertemplate="%{x}<br>%{y:,.2f} ₽<extra></extra>",
            )
        ]
    )
    fig.update_layout(xaxis_title=None, yaxis_title="Расходы, ₽", bargap=0.35)
    return _layout(fig)


def daily_line(rows: list[dict]) -> go.Figure:
    fig = go.Figure(
        data=[
            go.Scatter(
                x=[row["label"] for row in rows],
                y=[_amount(row["total"]) for row in rows],
                mode="lines+markers",
                line=dict(color="#111111", width=2),
                fill="tozeroy",
                fillcolor="rgba(17, 17, 17, 0.08)",
                hovertemplate="%{x}<br>%{y:,.2f} ₽<extra></extra>",
            )
        ]
    )
    fig.update_layout(yaxis_title="Расходы, ₽", xaxis_title=None)
    return _layout(fig)


def price_line(points: list[dict]) -> go.Figure:
    fig = go.Figure(
        data=[
            go.Scatter(
                x=[point["date"] for point in points],
                y=[_amount(point["unit_price"]) for point in points],
                mode="lines+markers",
                line=dict(color="#111111", width=2),
                marker=dict(size=8),
                customdata=[
                    [point.get("store_name") or "Магазин не указан", point.get("product_name")]
                    for point in points
                ],
                hovertemplate=(
                    "%{x}<br>%{y:,.2f} ₽<br>%{customdata[0]}<br>"
                    "%{customdata[1]}<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(yaxis_title="Цена за единицу, ₽", xaxis_title=None)
    fig.update_xaxes(tickformat="%d.%m.%y", hoverformat="%d.%m.%Y", nticks=5)
    return _layout(fig)


def store_price_bar(rows: list[dict]) -> go.Figure:
    rows = sorted(rows, key=lambda row: _amount(row.get("average_price")))
    fig = go.Figure(
        data=[
            go.Bar(
                x=[_amount(row["average_price"]) for row in rows],
                y=[row["store_name"] for row in rows],
                orientation="h",
                marker_color=COLORS[: len(rows)],
                hovertemplate="%{y}<br>%{x:,.2f} ₽<extra></extra>",
            )
        ]
    )
    fig.update_layout(xaxis_title="Средняя цена, ₽", yaxis_title=None)
    return _layout(fig, height=max(260, 60 * len(rows) + 100))


def monthly_change_bar(rows: list[dict]) -> go.Figure:
    """Month-over-month change in rubles (first month has no comparison)."""
    labels: list[str] = []
    changes: list[float] = []
    previous: float | None = None
    for row in rows:
        current = _amount(row["total"])
        if previous is not None:
            labels.append(row["label"])
            changes.append(current - previous)
        previous = current
    colors = ["#111111" if value >= 0 else "#B3B3B3" for value in changes]
    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=changes,
                marker_color=colors,
                hovertemplate="%{x}<br>%{y:+,.2f} ₽<extra></extra>",
            )
        ]
    )
    fig.update_layout(yaxis_title="Изменение, ₽", xaxis_title=None)
    return _layout(fig)
