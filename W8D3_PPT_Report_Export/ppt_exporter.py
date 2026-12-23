"""CSV EDA extraction, matplotlib chart rendering, Groq summary, and 7-slide PPTX export."""

from __future__ import annotations

import io
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from dotenv import load_dotenv
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV_PATH = BASE_DIR.parent / "da_b2b_orders.csv"
TEMP_DIR = BASE_DIR / "temp_sessions"


class CSVInputError(ValueError):
    """Raised when uploaded CSV input is invalid or empty."""


class GroqSummaryError(RuntimeError):
    """Raised when Groq/LLM generation fails or is unconfigured."""


class SessionNotFoundError(KeyError):
    """Raised when a session_id is missing."""


@dataclass
class PPTInsight:
    index: int
    title: str
    headline_metric: str
    details: list[str]
    implication: str
    chart_kind: str
    chart_labels: list[str]
    chart_values: list[float]
    chart_ylabel: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "headline_metric": self.headline_metric,
            "details": self.details,
            "implication": self.implication,
            "chart_kind": self.chart_kind,
            "chart_labels": self.chart_labels,
            "chart_values": self.chart_values,
            "chart_ylabel": self.chart_ylabel,
        }


@dataclass
class PPTSession:
    session_id: str
    filename: str
    temp_csv_path: Path
    dataframe: pd.DataFrame
    row_count: int
    column_count: int
    columns: list[str]
    insights: list[PPTInsight]
    executive_summary: str = ""
    word_count: int = 0
    recommendations: list[str] = field(default_factory=list)
    model_used: str = ""


def parse_csv_bytes(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Validate and parse CSV bytes with Pandas."""
    if not filename or not filename.lower().endswith(".csv"):
        raise CSVInputError(f"Only .csv files are supported, got '{filename}'.")
    if not raw_bytes or not raw_bytes.strip():
        raise CSVInputError(f"Uploaded file '{filename}' is empty.")

    df = None
    last_err: Exception | None = None
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(io.StringIO(raw_bytes.decode(enc)))
            break
        except Exception as exc:
            last_err = exc

    if df is None:
        raise CSVInputError(f"Could not parse CSV '{filename}': {last_err}")

    df.columns = [str(col).strip() for col in df.columns]
    if df.empty or len(df.columns) == 0:
        raise CSVInputError(f"CSV '{filename}' contains 0 rows.")
    return df


def extract_5_ppt_insights(df: pd.DataFrame, dataset_name: str) -> list[PPTInsight]:
    """Extract 5 visualizable insights with chart series for the PPTX deck."""
    rows = len(df)
    required = {
        "destination_country",
        "order_value_inr_realized",
        "order_date",
        "shipment_status",
        "origin_port",
        "fx_gain_loss_inr",
        "compliance_flag_type",
        "compliance_delay_days",
    }

    if required.issubset(df.columns):
        # 1. Top 5 destination countries by realized revenue
        top5 = (
            df.groupby("destination_country")["order_value_inr_realized"]
            .sum()
            .sort_values(ascending=False)
            .head(5)
            .round(2)
        )
        total_rev = float(df["order_value_inr_realized"].sum())
        top5_share = round((float(top5.sum()) / total_rev) * 100, 2) if total_rev else 0.0

        # 2. Monthly realized revenue trend
        temp = df.copy()
        temp["month"] = pd.to_datetime(temp["order_date"], errors="coerce").dt.to_period("M").astype(str)
        monthly = temp.groupby("month")["order_value_inr_realized"].sum().sort_index().round(2)
        peak_month = str(monthly.idxmax())
        peak_val = float(monthly.max())

        # 3. Shipment status distribution
        status_counts = df["shipment_status"].value_counts()
        late_cnt = int(status_counts.get("Delivered Late", 0))
        late_pct = round((late_cnt / rows) * 100, 2)

        # 4. Net FX gain/loss by origin port
        port_fx = df.groupby("origin_port")["fx_gain_loss_inr"].sum().sort_values().round(2)
        net_fx = round(float(df["fx_gain_loss_inr"].sum()), 2)

        # 5. Compliance flag types (excluding None)
        flagged = df[df["compliance_flag_type"].astype(str).str.lower() != "none"]
        flag_counts = flagged["compliance_flag_type"].value_counts().head(5)
        avg_flag_delay = round(float(flagged["compliance_delay_days"].mean()), 2) if len(flagged) else 0.0

        return [
            PPTInsight(
                index=1,
                title="Top 5 Export Revenue Markets",
                headline_metric=f"Top 5 markets drive {top5_share}% of revenue",
                details=[
                    f"Total realized revenue across {rows:,} shipments in {dataset_name}: INR {total_rev:,.2f}.",
                    f"Leader {top5.index[0]} generated INR {float(top5.iloc[0]):,.2f}.",
                ],
                implication="Prioritize carrier capacity and key-account retention in top 5 destinations.",
                chart_kind="bar",
                chart_labels=[str(k) for k in top5.index.tolist()],
                chart_values=[round(float(v) / 1e6, 2) for v in top5.values.tolist()],
                chart_ylabel="Revenue (INR Millions)",
            ),
            PPTInsight(
                index=2,
                title="Monthly Revenue Trend",
                headline_metric=f"Peak month {peak_month}: INR {peak_val:,.2f}",
                details=[
                    f"Tracked {len(monthly)} active billing months across the export dataset.",
                    f"Monthly average realized revenue is INR {float(monthly.mean()):,.2f}.",
                ],
                implication="Align working capital and container bookings ahead of peak dispatch months.",
                chart_kind="line",
                chart_labels=[str(k) for k in monthly.index.tolist()],
                chart_values=[round(float(v) / 1e6, 2) for v in monthly.values.tolist()],
                chart_ylabel="Monthly Revenue (INR M)",
            ),
            PPTInsight(
                index=3,
                title="Shipment Delivery Performance",
                headline_metric=f"{late_pct}% orders delivered late ({late_cnt}/{rows})",
                details=[
                    f"Delivered On-Time: {int(status_counts.get('Delivered On-Time', 0))} shipments.",
                    f"Customs Hold / Delayed: {int(status_counts.get('Customs Hold / Delayed', 0))} shipments.",
                ],
                implication="Tighten transit SLA tracking to move late shipments back to on-time status.",
                chart_kind="bar",
                chart_labels=[str(k) for k in status_counts.index.tolist()],
                chart_values=[float(v) for v in status_counts.values.tolist()],
                chart_ylabel="Order Count",
            ),
            PPTInsight(
                index=4,
                title="FX Gain / Loss by Indian Port",
                headline_metric=f"Net FX impact: INR {net_fx:,.2f}",
                details=[
                    f"Worst port loss at {port_fx.index[0]}: INR {float(port_fx.iloc[0]):,.2f}.",
                    f"Positive FX gain at {port_fx.index[-1]}: INR {float(port_fx.iloc[-1]):+,.2f}.",
                ],
                implication="Apply currency hedging on high-volume receivables routed through Chennai Port.",
                chart_kind="bar",
                chart_labels=[str(k).split(" (")[0] for k in port_fx.index.tolist()],
                chart_values=[round(float(v) / 1e5, 2) for v in port_fx.values.tolist()],
                chart_ylabel="Net FX (INR Lakhs)",
            ),
            PPTInsight(
                index=5,
                title="Compliance Exception Drivers",
                headline_metric=f"{len(flagged)} flagged orders (avg {avg_flag_delay} delay days)",
                details=[
                    f"Top issue: {flag_counts.index[0]} ({int(flag_counts.iloc[0])} orders)." if len(flag_counts) else "No compliance flags.",
                    "Documentation and inspection holds add avoidable clearance wait times.",
                ],
                implication="Run pre-dispatch document checks to eliminate repeat customs holds.",
                chart_kind="barh",
                chart_labels=[str(k) for k in flag_counts.index.tolist()],
                chart_values=[float(v) for v in flag_counts.values.tolist()],
                chart_ylabel="Flagged Orders",
            ),
        ]

    # Generic fallback for arbitrary CSVs
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    missing_counts = df.isna().sum().sort_values(ascending=False).head(5)

    insights: list[PPTInsight] = [
        PPTInsight(
            index=1,
            title="Missing Values by Column",
            headline_metric=f"{rows:,} rows x {len(df.columns)} cols",
            details=[f"Dataset {dataset_name} contains {int(df.isna().sum().sum())} missing cells."],
            implication="Clean top null-bearing columns before production reporting.",
            chart_kind="bar",
            chart_labels=[str(k) for k in missing_counts.index.tolist()],
            chart_values=[float(v) for v in missing_counts.values.tolist()],
            chart_ylabel="Missing Cells",
        )
    ]

    for slot in range(2, 6):
        if cat_cols and num_cols and slot == 2:
            grp = df.groupby(cat_cols[0])[num_cols[0]].sum().sort_values(ascending=False).head(5)
            insights.append(
                PPTInsight(
                    index=slot,
                    title=f"Top {cat_cols[0]} by {num_cols[0]}",
                    headline_metric=f"Leader: {grp.index[0]}",
                    details=[f"{k}: {float(v):,.2f}" for k, v in grp.head(3).items()],
                    implication="Prioritize leading segments.",
                    chart_kind="bar",
                    chart_labels=[str(k) for k in grp.index.tolist()],
                    chart_values=[float(v) for v in grp.values.tolist()],
                    chart_ylabel=num_cols[0],
                )
            )
        elif cat_cols:
            col = cat_cols[min(slot - 2, len(cat_cols) - 1)]
            vc = df[col].astype(str).value_counts().head(5)
            insights.append(
                PPTInsight(
                    index=slot,
                    title=f"Category Breakdown ({col})",
                    headline_metric=f"{df[col].nunique()} unique values",
                    details=[f"Top category {vc.index[0]} appears {int(vc.iloc[0])} times."],
                    implication="Monitor high-frequency categories.",
                    chart_kind="bar",
                    chart_labels=[str(k) for k in vc.index.tolist()],
                    chart_values=[float(v) for v in vc.values.tolist()],
                    chart_ylabel="Row Count",
                )
            )
        elif num_cols:
            col = num_cols[min(slot - 2, len(num_cols) - 1)]
            s = df[col].dropna().head(10)
            insights.append(
                PPTInsight(
                    index=slot,
                    title=f"Metric Profile ({col})",
                    headline_metric=f"Mean: {float(df[col].mean()):,.2f}",
                    details=[f"Min: {float(df[col].min()):,.2f}, Max: {float(df[col].max()):,.2f}."],
                    implication="Track metric variance across records.",
                    chart_kind="line",
                    chart_labels=[str(i + 1) for i in range(len(s))],
                    chart_values=[float(v) for v in s.tolist()],
                    chart_ylabel=col,
                )
            )
        else:
            insights.append(
                PPTInsight(
                    index=slot,
                    title=f"Schema Overview ({slot})",
                    headline_metric=f"{len(df.columns)} columns",
                    details=[f"Analyzed {rows:,} records."],
                    implication="Ready for downstream review.",
                    chart_kind="bar",
                    chart_labels=["Rows", "Cols"],
                    chart_values=[float(rows), float(len(df.columns))],
                    chart_ylabel="Count",
                )
            )
    return insights


def render_insight_chart_png(insight: PPTInsight) -> bytes:
    """Render a crisp matplotlib PNG chart for embedding on a PowerPoint insight slide."""
    fig, ax = plt.subplots(figsize=(5.6, 3.8), dpi=150)
    labels = insight.chart_labels
    values = insight.chart_values

    if insight.chart_kind == "line":
        ax.plot(range(len(labels)), values, marker="o", color="#0f766e", linewidth=2.2)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=40, ha="right", fontsize=8)
        ax.set_ylabel(insight.chart_ylabel, fontsize=9)
    elif insight.chart_kind == "barh":
        y_pos = range(len(labels))
        ax.barh(list(y_pos), values, color="#0f766e")
        ax.set_yticks(list(y_pos))
        ax.set_yticklabels(labels, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel(insight.chart_ylabel, fontsize=9)
    else:
        colors = ["#dc2626" if v < 0 else "#0f766e" for v in values]
        ax.bar(range(len(labels)), values, color=colors)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=20, ha="right", fontsize=8)
        ax.set_ylabel(insight.chart_ylabel, fontsize=9)
        if any(v < 0 for v in values):
            ax.axhline(0, color="#475569", linewidth=0.9)

    ax.set_title(insight.title, fontsize=11, fontweight="bold", color="#0f172a")
    ax.grid(axis="y" if insight.chart_kind != "barh" else "x", linestyle="--", alpha=0.4)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def build_groq_summary_prompt(insights: list[PPTInsight], dataset_name: str) -> str:
    """Build a Groq prompt asking for a ~200-word executive summary and 3 recommendations."""
    blocks = []
    for item in insights:
        blocks.append(
            f"{item.index}. {item.title} ({item.headline_metric}): {' '.join(item.details)} "
            f"Implication: {item.implication}"
        )
    return (
        f"You are preparing an executive PowerPoint report for '{dataset_name}'.\n"
        "Given these 5 data insights:\n"
        + "\n".join(blocks)
        + "\n\n"
        "Write an executive summary of approximately 200 words (between 185 and 215 words) "
        "in clear, plain business prose grounded strictly in the metrics above. Do not use bullets or emojis.\n\n"
        "Then add a line 'RECOMMENDATIONS:' followed by 3 numbered executive action items (1., 2., 3.)."
    )


def _parse_summary_response(text: str) -> tuple[str, list[str]]:
    cleaned = text.strip()
    if "RECOMMENDATIONS:" in cleaned:
        summary_part, rec_part = cleaned.split("RECOMMENDATIONS:", 1)
    else:
        summary_part, rec_part = cleaned, ""

    summary = re.sub(r"\s+", " ", summary_part).strip()
    recs: list[str] = []
    for line in rec_part.splitlines():
        line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
        if line:
            recs.append(line)

    if not recs:
        recs = [
            "Enforce pre-shipment customs and documentation validation to cut flagged delays.",
            "Hedge FX exposure for Chennai Port and EUR-settled receivables.",
            "Allocate priority carrier slots to the top 5 destination markets.",
        ]
    return summary, recs[:3]


def _call_gemini_fallback(prompt: str, api_key: str, model_name: str) -> tuple[str, str]:
    import httpx

    clean_model = model_name.strip()
    if clean_model.startswith("gemini/"):
        clean_model = clean_model.split("/", 1)[1]
    if clean_model.startswith("models/"):
        clean_model = clean_model.split("/", 1)[1]
    if not clean_model:
        clean_model = "gemini-2.5-flash"

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{clean_model}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 650},
    }
    response = None
    for attempt in range(3):
        response = httpx.post(url, params={"key": api_key}, json=payload, timeout=60.0)
        if response.status_code not in (429, 503) or attempt == 2:
            break
        time.sleep(2 * (attempt + 1))

    assert response is not None
    if response.status_code != 200:
        raise GroqSummaryError(f"Gemini fallback error ({response.status_code}): {response.text}")
    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise GroqSummaryError(f"Gemini fallback returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise GroqSummaryError("Gemini fallback returned an empty response.")
    return text, f"gemini-fallback:{clean_model}"


def default_groq_caller(prompt: str) -> tuple[str, str]:
    """Call Groq chat completions API (or fall back to Gemini if only GEMINI_API_KEY is set)."""
    load_dotenv(BASE_DIR / ".env")
    w5d1_env = BASE_DIR.parent / "W5D1_PandasAI" / ".env"
    if w5d1_env.exists():
        load_dotenv(w5d1_env, override=False)

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"

    if not api_key:
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        if gemini_key:
            return _call_gemini_fallback(
                prompt,
                gemini_key,
                os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            )
        raise GroqSummaryError(
            "GROQ_API_KEY is not set. Add GROQ_API_KEY to W8D3_PPT_Report_Export/.env."
        )

    try:
        from groq import Groq
    except ImportError as exc:
        raise GroqSummaryError(
            "groq package is not installed. Run: pip install -r W8D3_PPT_Report_Export/requirements.txt"
        ) from exc

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You write crisp executive reports grounded strictly in provided data.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=600,
        )
        content = completion.choices[0].message.content or ""
    except Exception as exc:
        raise GroqSummaryError(f"Groq API request failed: {exc}") from exc

    if not content.strip():
        raise GroqSummaryError("Groq returned an empty response.")
    return content, model


def build_ppt_report(session: PPTSession) -> bytes:
    """Export a 7-slide PPTX deck: title + 5 insight slides (with embedded charts) + recommendation."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    navy = RGBColor(15, 23, 42)
    teal = RGBColor(15, 118, 110)
    slate = RGBColor(51, 65, 85)
    light_bg = RGBColor(241, 245, 249)
    white = RGBColor(255, 255, 255)

    def _add_header_and_footer(slide: Any, title_text: str, slide_num: int) -> None:
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.05))
        bar.fill.solid()
        bar.fill.fore_color.rgb = navy
        bar.line.fill.background()

        tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.22), Inches(12.1), Inches(0.65))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title_text
        p.font.size = Pt(22)
        p.font.bold = True
        p.font.color.rgb = white

        footer = slide.shapes.add_textbox(Inches(0.6), Inches(7.05), Inches(12.1), Inches(0.35))
        ftf = footer.text_frame
        fp = ftf.paragraphs[0]
        fp.text = f"TradeSight Analytics Report | {session.filename} | Slide {slide_num} of 7"
        fp.font.size = Pt(10)
        fp.font.color.rgb = RGBColor(100, 116, 139)

    # Slide 1: Title Slide
    s1 = prs.slides.add_slide(blank)
    bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = navy
    bg.line.fill.background()

    bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.8), Inches(0.14), Inches(3.8))
    bar.fill.solid()
    bar.fill.fore_color.rgb = teal
    bar.line.fill.background()

    title_tb = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(11.0), Inches(4.0))
    ttf = title_tb.text_frame
    ttf.word_wrap = True
    p1 = ttf.paragraphs[0]
    p1.text = "Automated Executive Analytics Report"
    p1.font.size = Pt(38)
    p1.font.bold = True
    p1.font.color.rgb = white

    p2 = ttf.add_paragraph()
    p2.text = f"\nDataset: {session.filename} ({session.row_count:,} rows x {session.column_count} columns)"
    p2.font.size = Pt(18)
    p2.font.color.rgb = RGBColor(203, 213, 225)

    p3 = ttf.add_paragraph()
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    p3.text = f"\nGenerated via python-pptx + Groq ({session.model_used or 'AI Summary'}) | {date_str}"
    p3.font.size = Pt(14)
    p3.font.color.rgb = RGBColor(148, 163, 184)
    s1.notes_slide.notes_text_frame.text = (
        f"Title slide for {session.filename} ({session.row_count} rows)."
    )

    # Slides 2-6: 5 Insight Slides with Embedded Matplotlib Charts
    for item in session.insights[:5]:
        slide = prs.slides.add_slide(blank)
        _add_header_and_footer(slide, f"Insight {item.index} of 5: {item.title}", item.index + 1)

        # Left column: KPI callout + bullets + implication
        kpi = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), Inches(1.35), Inches(5.8), Inches(1.05))
        kpi.fill.solid()
        kpi.fill.fore_color.rgb = teal
        kpi.line.fill.background()

        ktb = slide.shapes.add_textbox(Inches(0.8), Inches(1.52), Inches(5.4), Inches(0.75))
        ktf = ktb.text_frame
        ktf.word_wrap = True
        kp = ktf.paragraphs[0]
        kp.text = item.headline_metric
        kp.font.size = Pt(17)
        kp.font.bold = True
        kp.font.color.rgb = white

        det = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(2.6), Inches(5.8), Inches(2.75))
        det.fill.solid()
        det.fill.fore_color.rgb = light_bg
        det.line.color.rgb = RGBColor(203, 213, 225)

        dtb = slide.shapes.add_textbox(Inches(0.8), Inches(2.78), Inches(5.4), Inches(2.4))
        dtf = dtb.text_frame
        dtf.word_wrap = True
        for idx, line in enumerate(item.details):
            dp = dtf.paragraphs[0] if idx == 0 else dtf.add_paragraph()
            dp.text = f"- {line}"
            dp.font.size = Pt(14)
            dp.font.color.rgb = navy
            dp.space_after = Pt(10)

        imp_tb = slide.shapes.add_textbox(Inches(0.6), Inches(5.55), Inches(5.8), Inches(1.2))
        itf = imp_tb.text_frame
        itf.word_wrap = True
        ip = itf.paragraphs[0]
        ip.text = f"Business Implication: {item.implication}"
        ip.font.size = Pt(13)
        ip.font.bold = True
        ip.font.color.rgb = slate

        # Right column: Embedded PNG Chart
        chart_png = render_insight_chart_png(item)
        slide.shapes.add_picture(
            io.BytesIO(chart_png),
            Inches(6.65),
            Inches(1.35),
            width=Inches(6.1),
        )
        slide.notes_slide.notes_text_frame.text = (
            f"Insight {item.index}: {item.headline_metric}. {item.implication}"
        )

    # Slide 7: Executive Summary + Recommendations Slide
    s7 = prs.slides.add_slide(blank)
    _add_header_and_footer(s7, "Executive Summary & Strategic Recommendations", 7)

    left_card = s7.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(1.35), Inches(7.2), Inches(5.4))
    left_card.fill.solid()
    left_card.fill.fore_color.rgb = light_bg
    left_card.line.color.rgb = RGBColor(203, 213, 225)

    left_tb = s7.shapes.add_textbox(Inches(0.85), Inches(1.55), Inches(6.7), Inches(5.0))
    ltf = left_tb.text_frame
    ltf.word_wrap = True
    lh = ltf.paragraphs[0]
    lh.text = f"AI Executive Summary ({session.word_count} words)"
    lh.font.size = Pt(17)
    lh.font.bold = True
    lh.font.color.rgb = teal
    lh.space_after = Pt(8)

    lb = ltf.add_paragraph()
    lb.text = session.executive_summary or "Run AI summary generation before exporting."
    lb.font.size = Pt(12.5)
    lb.font.color.rgb = navy

    right_card = s7.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(8.05), Inches(1.35), Inches(4.7), Inches(5.4))
    right_card.fill.solid()
    right_card.fill.fore_color.rgb = white
    right_card.line.color.rgb = teal

    right_tb = s7.shapes.add_textbox(Inches(8.3), Inches(1.55), Inches(4.2), Inches(5.0))
    rtf = right_tb.text_frame
    rtf.word_wrap = True
    rh = rtf.paragraphs[0]
    rh.text = "Recommended Actions"
    rh.font.size = Pt(17)
    rh.font.bold = True
    rh.font.color.rgb = navy
    rh.space_after = Pt(10)

    recs = session.recommendations or [
        "Enforce pre-shipment customs verification.",
        "Hedge FX losses at Chennai Port.",
        "Prioritize top 5 export corridors.",
    ]
    for idx, rec in enumerate(recs, start=1):
        rp = rtf.add_paragraph()
        rp.text = f"{idx}. {rec}"
        rp.font.size = Pt(13.5)
        rp.font.color.rgb = slate
        rp.space_after = Pt(12)

    s7.notes_slide.notes_text_frame.text = (
        "Summary & recommendations generated from the 5 verified dataset insights."
    )

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


class PPTReportService:
    """Orchestrates CSV upload -> 5 chart-backed insights -> Groq summary -> 7-slide PPTX export."""

    def __init__(
        self,
        *,
        temp_dir: str | Path | None = None,
        groq_caller: Callable[[str], tuple[str, str]] | None = None,
    ) -> None:
        self.temp_dir = Path(temp_dir) if temp_dir else TEMP_DIR
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.groq_caller = groq_caller or default_groq_caller
        self.sessions: dict[str, PPTSession] = {}

    def upload_csv(self, raw_bytes: bytes, filename: str) -> PPTSession:
        df = parse_csv_bytes(raw_bytes, filename)
        session_id = str(uuid.uuid4())[:8]
        safe_name = Path(filename).name
        temp_path = self.temp_dir / f"{session_id}_{safe_name}"
        temp_path.write_bytes(raw_bytes)

        insights = extract_5_ppt_insights(df, safe_name)
        session = PPTSession(
            session_id=session_id,
            filename=safe_name,
            temp_csv_path=temp_path,
            dataframe=df,
            row_count=len(df),
            column_count=len(df.columns),
            columns=list(df.columns),
            insights=insights,
        )
        self.sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> PPTSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError(f"Unknown session_id '{session_id}'.")
        return session

    def generate_summary(self, session_id: str) -> dict[str, Any]:
        session = self.get_session(session_id)
        prompt = build_groq_summary_prompt(session.insights, session.filename)
        raw_text, model_used = self.groq_caller(prompt)
        summary, recs = _parse_summary_response(raw_text)

        session.executive_summary = summary
        session.word_count = len(summary.split())
        session.recommendations = recs
        session.model_used = model_used

        return {
            "session_id": session.session_id,
            "dataset": session.filename,
            "model": model_used,
            "prompt": prompt,
            "executive_summary": summary,
            "word_count": session.word_count,
            "recommendations": recs,
        }

    def export_ppt(self, session_id: str) -> tuple[bytes, str]:
        session = self.get_session(session_id)
        ppt_bytes = build_ppt_report(session)
        stem = Path(session.filename).stem
        return ppt_bytes, f"{stem}_ppt_report.pptx"
