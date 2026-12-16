"""Chart generation engine producing both Plotly and Apache ECharts specs from CSV data."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV_PATH = BASE_DIR.parent / "da_b2b_orders.csv"


class ChartInputError(ValueError):
    """Raised when the CSV input or chart prompt is invalid."""


def load_csv_bytes(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Validate and parse uploaded CSV bytes into a Pandas DataFrame."""
    if not filename.lower().endswith(".csv"):
        raise ChartInputError(f"Only .csv files are supported, got '{filename}'.")
    if not raw_bytes or not raw_bytes.strip():
        raise ChartInputError(f"Uploaded file '{filename}' is empty.")

    df = None
    last_err: Exception | None = None
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(io.StringIO(raw_bytes.decode(enc)))
            break
        except Exception as exc:
            last_err = exc

    if df is None:
        raise ChartInputError(f"Could not parse CSV '{filename}': {last_err}")

    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        raise ChartInputError(f"CSV '{filename}' contains 0 rows.")
    return df


def load_csv_file(csv_path: str | Path) -> pd.DataFrame:
    """Load a CSV dataset from disk."""
    path = Path(csv_path)
    if not path.exists():
        raise ChartInputError(f"CSV file not found: {path}")
    return load_csv_bytes(path.read_bytes(), path.name)


def detect_chart_intent(prompt: str) -> str:
    """Map a natural-language CIA prompt to a supported chart builder key."""
    text = (prompt or "").strip().lower()
    if not text:
        raise ChartInputError("Chart prompt cannot be empty.")

    if any(k in text for k in ("port", "fx", "currency", "chennai", "ennore", "kattupalli")):
        return "port_fx"
    if any(k in text for k in ("status", "late", "on-time", "customs", "hold", "delivery")):
        return "shipment_status"
    if any(k in text for k in ("mode", "sea", "air", "shipping cost", "freight")):
        return "shipping_mode"
    if any(k in text for k in ("month", "trend", "time", "over time", "date")):
        return "monthly_revenue"
    if any(k in text for k in ("country", "countries", "profit", "destination", "top")):
        return "country_profit"

    raise ChartInputError(
        "Could not match prompt to a chart. Try asking about countries, ports/FX, "
        "shipment status, shipping mode, or monthly revenue trend."
    )


def _build_country_profit(df: pd.DataFrame) -> dict[str, Any]:
    grouped = (
        df.groupby("destination_country", as_index=False)["gross_profit_inr"]
        .sum()
        .sort_values("gross_profit_inr", ascending=False)
        .head(8)
    )
    grouped["gross_profit_inr"] = grouped["gross_profit_inr"].round(2)

    title = "Top Destination Countries by Gross Profit (INR)"
    fig = px.bar(
        grouped,
        x="destination_country",
        y="gross_profit_inr",
        title=title,
        text_auto=".2s",
        color="gross_profit_inr",
        color_continuous_scale="Teal",
    )
    fig.update_layout(xaxis_title="Destination Country", yaxis_title="Gross Profit (INR)")

    echarts_option = {
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "axis"},
        "grid": {"left": "10%", "right": "6%", "bottom": "15%", "containLabel": True},
        "xAxis": {
            "type": "category",
            "data": grouped["destination_country"].tolist(),
            "axisLabel": {"rotate": 20},
        },
        "yAxis": {"type": "value", "name": "INR"},
        "series": [
            {
                "name": "Gross Profit (INR)",
                "type": "bar",
                "data": grouped["gross_profit_inr"].tolist(),
                "itemStyle": {"color": "#0f766e"},
            }
        ],
    }
    return {
        "intent": "country_profit",
        "title": title,
        "plotly_spec": json.loads(fig.to_json()),
        "echarts_option": echarts_option,
        "plotly_figure": fig,
        "rows_used": len(grouped),
    }


def _build_port_fx(df: pd.DataFrame) -> dict[str, Any]:
    grouped = (
        df.groupby("origin_port", as_index=False)["fx_gain_loss_inr"]
        .sum()
        .sort_values("fx_gain_loss_inr")
    )
    grouped["fx_gain_loss_inr"] = grouped["fx_gain_loss_inr"].round(2)
    colors = ["#dc2626" if val < 0 else "#16a34a" for val in grouped["fx_gain_loss_inr"]]

    title = "Net FX Gain / Loss (INR) by Indian Origin Port"
    fig = go.Figure(
        data=[
            go.Bar(
                x=grouped["origin_port"].tolist(),
                y=grouped["fx_gain_loss_inr"].tolist(),
                marker_color=colors,
                text=[f"{v:,.2f}" for v in grouped["fx_gain_loss_inr"]],
                textposition="outside",
            )
        ]
    )
    fig.update_layout(title=title, xaxis_title="Indian Origin Port", yaxis_title="Net FX Gain/Loss (INR)")

    echarts_option = {
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "axis"},
        "grid": {"left": "10%", "right": "6%", "bottom": "14%", "containLabel": True},
        "xAxis": {"type": "category", "data": grouped["origin_port"].tolist()},
        "yAxis": {"type": "value", "name": "FX Gain/Loss (INR)"},
        "series": [
            {
                "name": "Net FX (INR)",
                "type": "bar",
                "data": [
                    {"value": float(val), "itemStyle": {"color": "#dc2626" if val < 0 else "#16a34a"}}
                    for val in grouped["fx_gain_loss_inr"]
                ],
            }
        ],
    }
    return {
        "intent": "port_fx",
        "title": title,
        "plotly_spec": json.loads(fig.to_json()),
        "echarts_option": echarts_option,
        "plotly_figure": fig,
        "rows_used": len(grouped),
    }


def _build_shipment_status(df: pd.DataFrame) -> dict[str, Any]:
    counts = df["shipment_status"].value_counts().reset_index()
    counts.columns = ["shipment_status", "order_count"]

    title = "Export Orders by Shipment Status"
    fig = px.pie(
        counts,
        names="shipment_status",
        values="order_count",
        title=title,
        hole=0.4,
    )

    echarts_option = {
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "item", "formatter": "{b}: {c} ({d}%)"},
        "legend": {"bottom": "0%"},
        "series": [
            {
                "name": "Shipment Status",
                "type": "pie",
                "radius": ["40%", "70%"],
                "data": [
                    {"name": str(row["shipment_status"]), "value": int(row["order_count"])}
                    for _, row in counts.iterrows()
                ],
            }
        ],
    }
    return {
        "intent": "shipment_status",
        "title": title,
        "plotly_spec": json.loads(fig.to_json()),
        "echarts_option": echarts_option,
        "plotly_figure": fig,
        "rows_used": len(counts),
    }


def _build_shipping_mode(df: pd.DataFrame) -> dict[str, Any]:
    grouped = (
        df.groupby("shipping_mode", as_index=False)
        .agg(order_count=("order_id", "count"), avg_shipping_cost_inr=("shipping_cost_inr", "mean"))
    )
    grouped["avg_shipping_cost_inr"] = grouped["avg_shipping_cost_inr"].round(2)

    title = "Order Count vs Average Shipping Cost (INR) by Mode"
    fig = go.Figure(
        data=[
            go.Bar(
                name="Order Count",
                x=grouped["shipping_mode"].tolist(),
                y=grouped["order_count"].tolist(),
                yaxis="y",
                offsetgroup=1,
            ),
            go.Bar(
                name="Avg Shipping Cost (INR)",
                x=grouped["shipping_mode"].tolist(),
                y=grouped["avg_shipping_cost_inr"].tolist(),
                yaxis="y2",
                offsetgroup=2,
            ),
        ]
    )
    fig.update_layout(
        title=title,
        barmode="group",
        yaxis={"title": "Order Count"},
        yaxis2={"title": "Avg Shipping Cost (INR)", "overlaying": "y", "side": "right"},
    )

    echarts_option = {
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "axis"},
        "legend": {"bottom": "0%"},
        "xAxis": {"type": "category", "data": grouped["shipping_mode"].tolist()},
        "yAxis": [
            {"type": "value", "name": "Orders"},
            {"type": "value", "name": "Avg Cost (INR)"},
        ],
        "series": [
            {
                "name": "Order Count",
                "type": "bar",
                "yAxisIndex": 0,
                "data": [int(v) for v in grouped["order_count"]],
            },
            {
                "name": "Avg Shipping Cost (INR)",
                "type": "bar",
                "yAxisIndex": 1,
                "data": [float(v) for v in grouped["avg_shipping_cost_inr"]],
            },
        ],
    }
    return {
        "intent": "shipping_mode",
        "title": title,
        "plotly_spec": json.loads(fig.to_json()),
        "echarts_option": echarts_option,
        "plotly_figure": fig,
        "rows_used": len(grouped),
    }


def _build_monthly_revenue(df: pd.DataFrame) -> dict[str, Any]:
    temp = df.copy()
    temp["order_month"] = pd.to_datetime(temp["order_date"]).dt.to_period("M").astype(str)
    monthly = (
        temp.groupby("order_month", as_index=False)["order_value_inr_realized"]
        .sum()
        .sort_values("order_month")
    )
    monthly["order_value_inr_realized"] = monthly["order_value_inr_realized"].round(2)

    title = "Monthly Realized Export Revenue Trend (INR)"
    fig = px.line(
        monthly,
        x="order_month",
        y="order_value_inr_realized",
        markers=True,
        title=title,
    )
    fig.update_layout(xaxis_title="Order Month", yaxis_title="Realized Revenue (INR)")

    echarts_option = {
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "axis"},
        "grid": {"left": "10%", "right": "6%", "bottom": "14%", "containLabel": True},
        "xAxis": {"type": "category", "data": monthly["order_month"].tolist()},
        "yAxis": {"type": "value", "name": "INR"},
        "series": [
            {
                "name": "Realized Revenue (INR)",
                "type": "line",
                "smooth": True,
                "areaStyle": {"opacity": 0.15},
                "data": monthly["order_value_inr_realized"].tolist(),
            }
        ],
    }
    return {
        "intent": "monthly_revenue",
        "title": title,
        "plotly_spec": json.loads(fig.to_json()),
        "echarts_option": echarts_option,
        "plotly_figure": fig,
        "rows_used": len(monthly),
    }


CHART_BUILDERS = {
    "country_profit": _build_country_profit,
    "port_fx": _build_port_fx,
    "shipment_status": _build_shipment_status,
    "shipping_mode": _build_shipping_mode,
    "monthly_revenue": _build_monthly_revenue,
}


def generate_chart_bundle(
    df: pd.DataFrame,
    prompt: str | None = None,
    chart_type: str | None = None,
) -> dict[str, Any]:
    """Generate Plotly + ECharts specs either from an explicit chart_type or NL prompt."""
    key = chart_type.strip().lower() if chart_type else detect_chart_intent(prompt or "")
    builder = CHART_BUILDERS.get(key)
    if builder is None:
        raise ChartInputError(
            f"Unsupported chart_type '{key}'. Valid options: {', '.join(CHART_BUILDERS)}."
        )

    result = builder(df)
    # Remove non-JSON Figure object when returning API payload; callers needing HTML can use builder directly.
    result.pop("plotly_figure", None)
    return result
