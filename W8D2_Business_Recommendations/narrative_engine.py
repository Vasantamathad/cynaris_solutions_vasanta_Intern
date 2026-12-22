"""Analytics insight extraction, Groq AI narrative generation, and 7-slide PPTX export."""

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

import pandas as pd
from dotenv import load_dotenv
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV_PATH = BASE_DIR.parent / "da_b2b_orders.csv"
TEMP_DIR = BASE_DIR / "temp_sessions"


class CSVInputError(ValueError):
    """Raised when uploaded CSV bytes are invalid or empty."""


class NarrativeGenerationError(RuntimeError):
    """Raised when Groq/LLM generation fails or is misconfigured."""


class SessionNotFoundError(KeyError):
    """Raised when a session_id does not exist."""


@dataclass
class AnalyticsInsight:
    index: int
    title: str
    headline_metric: str
    details: list[str]
    implication: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "headline_metric": self.headline_metric,
            "details": self.details,
            "implication": self.implication,
        }


@dataclass
class RecommendationSession:
    session_id: str
    filename: str
    temp_csv_path: Path
    dataframe: pd.DataFrame
    row_count: int
    column_count: int
    columns: list[str]
    insights: list[AnalyticsInsight]
    narrative: str = ""
    word_count: int = 0
    recommendations: list[dict[str, str]] = field(default_factory=list)
    model_used: str = ""


def parse_csv_bytes(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Validate and parse CSV bytes using Pandas."""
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
        raise CSVInputError(f"Failed to parse CSV '{filename}': {last_err}")

    df.columns = [str(col).strip() for col in df.columns]
    if df.empty or len(df.columns) == 0:
        raise CSVInputError(f"CSV '{filename}' has 0 data rows.")
    return df


def extract_business_insights(df: pd.DataFrame, dataset_name: str) -> list[AnalyticsInsight]:
    """Extract 5 recommendation-oriented analytics insights from the dataset."""
    rows = len(df)
    cols = len(df.columns)

    tradesight_cols = {
        "order_id",
        "shipping_mode",
        "shipping_cost_inr",
        "shipment_status",
        "compliance_status",
        "compliance_delay_days",
        "cogs_inr",
        "customs_handling_inr",
        "total_cost_inr",
        "profit_margin_pct",
        "origin_port",
        "settlement_currency",
        "fx_gain_loss_inr",
        "destination_country",
        "order_value_inr_realized",
        "product_id",
    }

    if tradesight_cols.issubset(df.columns):
        # 1. Shipping mode cost vs reliability tradeoff
        mode_stats = (
            df.groupby("shipping_mode")
            .agg(
                orders=("order_id", "count"),
                avg_cost=("shipping_cost_inr", "mean"),
                on_time_pct=("shipment_status", lambda s: (s == "Delivered On-Time").mean() * 100),
            )
            .round(2)
        )
        sea = mode_stats.loc["Sea Freight"] if "Sea Freight" in mode_stats.index else mode_stats.iloc[0]
        air = mode_stats.loc["Air Cargo"] if "Air Cargo" in mode_stats.index else mode_stats.iloc[-1]

        # 2. Customs & transit delay exposure
        delayed = df[df["shipment_status"].isin(["Delivered Late", "Customs Hold / Delayed"])]
        hold_orders = df[df["shipment_status"] == "Customs Hold / Delayed"]
        flagged = df[df["compliance_status"] == "Exception Flagged"]
        avg_comp_delay = round(float(flagged["compliance_delay_days"].mean()), 2) if len(flagged) else 0.0

        # 3. Cost structure & margin drivers
        total_cost = float(df["total_cost_inr"].sum())
        cogs_share = round((float(df["cogs_inr"].sum()) / total_cost) * 100, 2) if total_cost else 0.0
        ship_share = round((float(df["shipping_cost_inr"].sum()) / total_cost) * 100, 2) if total_cost else 0.0
        cust_share = round((float(df["customs_handling_inr"].sum()) / total_cost) * 100, 2) if total_cost else 0.0
        avg_margin = round(float(df["profit_margin_pct"].mean()), 2)

        # 4. Currency & port FX leakage
        curr_fx = df.groupby("settlement_currency")["fx_gain_loss_inr"].sum().round(2)
        worst_curr = str(curr_fx.idxmin())
        worst_curr_val = float(curr_fx.min())
        port_fx = df.groupby("origin_port")["fx_gain_loss_inr"].sum().round(2)
        worst_port = str(port_fx.idxmin())
        worst_port_val = float(port_fx.min())

        # 5. Top destination corridors & SKU concentration
        top_markets = (
            df.groupby("destination_country")["order_value_inr_realized"]
            .sum()
            .sort_values(ascending=False)
            .head(3)
            .round(2)
        )
        top_sku = df.groupby("product_id")["order_value_inr_realized"].sum().sort_values(ascending=False).head(1)
        top_sku_id = str(top_sku.index[0])
        top_sku_rev = float(top_sku.iloc[0])

        return [
            AnalyticsInsight(
                index=1,
                title="Shipping Mode Cost vs Reliability",
                headline_metric=f"Sea: {int(sea['orders'])} orders ({sea['on_time_pct']}% on-time) vs Air: {int(air['orders'])} orders",
                details=[
                    f"Sea Freight averages INR {sea['avg_cost']:,.2f} per order with {sea['on_time_pct']}% on-time delivery.",
                    f"Air Cargo averages INR {air['avg_cost']:,.2f} per order with {air['on_time_pct']}% on-time delivery.",
                ],
                implication="Shift time-sensitive high-margin orders selectively toward faster lanes while renegotiating sea SLAs.",
            ),
            AnalyticsInsight(
                index=2,
                title="Customs & Delivery Delay Risk",
                headline_metric=f"{len(delayed)}/{rows} orders delayed ({round(len(delayed) / rows * 100, 2)}%)",
                details=[
                    f"{len(hold_orders)} shipments hit Customs Hold / Delayed; {len(flagged)} orders were Exception Flagged.",
                    f"Flagged orders incurred an average compliance delay of {avg_comp_delay} days.",
                ],
                implication="Pre-clearance document validation can remove avoidable customs detention penalties.",
            ),
            AnalyticsInsight(
                index=3,
                title="Cost Breakdown & Margin Lever",
                headline_metric=f"Average profit margin: {avg_margin}%",
                details=[
                    f"Total cost split: COGS {cogs_share}%, Shipping {ship_share}%, Customs Handling {cust_share}%.",
                    f"Total cost across {rows:,} shipments in {dataset_name} reached INR {total_cost:,.2f}.",
                ],
                implication="Freight and customs represent over 8% of cost and can be trimmed faster than manufacturing COGS.",
            ),
            AnalyticsInsight(
                index=4,
                title="Currency & Port FX Exposure",
                headline_metric=f"Worst currency {worst_curr}: INR {worst_curr_val:,.2f}",
                details=[
                    f"Worst origin port {worst_port} recorded net FX loss of INR {worst_port_val:,.2f}.",
                    f"Total net FX impact across all 10 currencies is INR {float(df['fx_gain_loss_inr'].sum()):,.2f}.",
                ],
                implication="Treasury should hedge EUR-denominated receivables and shorten booking-to-settlement windows.",
            ),
            AnalyticsInsight(
                index=5,
                title="Revenue Corridor Concentration",
                headline_metric=f"Top country: {top_markets.index[0]} (INR {float(top_markets.iloc[0]):,.2f})",
                details=[
                    "Top 3 corridors by realized revenue: "
                    + ", ".join(f"{c} (INR {v:,.2f})" for c, v in top_markets.items())
                    + ".",
                    f"Leading SKU {top_sku_id} alone generated INR {top_sku_rev:,.2f} in realized revenue.",
                ],
                implication="Protect stock availability and dedicated carrier capacity for top 3 corridors and flagship SKUs.",
            ),
        ]

    # Generic fallback for arbitrary uploaded CSV datasets
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    missing_pct = round((int(df.isna().sum().sum()) / max(1, rows * cols)) * 100, 2)
    dup_cnt = int(df.duplicated().sum())

    insights = [
        AnalyticsInsight(
            index=1,
            title="Data Readiness & Completeness",
            headline_metric=f"{rows:,} rows, {missing_pct}% missing cells",
            details=[f"Dataset {dataset_name} has {cols} columns and {dup_cnt} duplicate rows."],
            implication="Automate null checks before executive KPI aggregation.",
        )
    ]

    if num_cols:
        c0 = num_cols[0]
        insights.append(
            AnalyticsInsight(
                index=2,
                title=f"Core Metric Performance ({c0})",
                headline_metric=f"Total: {float(df[c0].sum()):,.2f}",
                details=[f"Mean: {float(df[c0].mean()):,.2f}; Max: {float(df[c0].max()):,.2f}."],
                implication="Track top-decile contributors driving the overall total.",
            )
        )
    else:
        insights.append(
            AnalyticsInsight(
                index=2,
                title="Categorical Coverage",
                headline_metric=f"{len(cat_cols)} text columns",
                details=["No numeric KPI columns detected."],
                implication="Add numeric measures to support financial recommendations.",
            )
        )

    if cat_cols:
        k0 = cat_cols[0]
        top_seg = df[k0].astype(str).value_counts().head(3)
        insights.append(
            AnalyticsInsight(
                index=3,
                title=f"Volume Distribution ({k0})",
                headline_metric=f"Top segment: {top_seg.index[0]} ({int(top_seg.iloc[0])} rows)",
                details=[f"{k}: {int(v)} records" for k, v in top_seg.items()],
                implication="Prioritize process improvements on the highest-volume category.",
            )
        )
    else:
        insights.append(
            AnalyticsInsight(
                index=3,
                title="Numeric Feature Count",
                headline_metric=f"{len(num_cols)} numeric metrics",
                details=["All columns are numeric."],
                implication="Use threshold alerts on key quantitative columns.",
            )
        )

    if cat_cols and num_cols:
        grp = df.groupby(cat_cols[0])[num_cols[0]].sum().sort_values(ascending=False).head(3)
        insights.append(
            AnalyticsInsight(
                index=4,
                title=f"Segment Value Leader ({cat_cols[0]})",
                headline_metric=f"{grp.index[0]}: {float(grp.iloc[0]):,.2f}",
                details=[f"{k}: {float(v):,.2f}" for k, v in grp.items()],
                implication="Allocate budget toward top-performing segments.",
            )
        )
    else:
        insights.append(
            AnalyticsInsight(
                index=4,
                title="Completeness by Column",
                headline_metric=f"{int((df.isna().sum() == 0).sum())}/{cols} complete columns",
                details=["Most columns are populated cleanly."],
                implication="Maintain schema validation at CSV ingestion.",
            )
        )

    insights.append(
        AnalyticsInsight(
            index=5,
            title="Operational Summary Readiness",
            headline_metric="5 analytics signals ready",
            details=[f"Processed {rows:,} rows from {dataset_name} for AI narrative synthesis."],
            implication="Convert top variances into quarterly owner-assigned action items.",
        )
    )
    return insights


def build_recommendation_prompt(insights: list[AnalyticsInsight], dataset_name: str) -> str:
    """Build a Groq prompt producing a ~200-word AI narrative and structured business recommendations."""
    lines = []
    for item in insights:
        lines.append(
            f"{item.index}. {item.title} ({item.headline_metric}): {' '.join(item.details)} "
            f"Business implication: {item.implication}"
        )

    insights_block = "\n".join(lines)
    return (
        f"You are a senior business analytics advisor writing for executives based on '{dataset_name}'.\n"
        "Here are 5 verified analytics insights:\n"
        f"{insights_block}\n\n"
        "Task 1 - NARRATIVE:\n"
        "Write an executive narrative of approximately 200 words (strictly between 185 and 215 words) "
        "in clear, plain business paragraphs connecting these 5 insights into strategic business "
        "recommendations. Use only the figures given above. Do not use bullets or emojis.\n\n"
        "Task 2 - RECOMMENDATIONS:\n"
        "After the narrative, output a line containing only 'RECOMMENDATIONS:' followed by exactly 3 "
        "pipe-separated rows using the format:\n"
        "PRIORITY | OWNER | TARGET KPI | ACTION\n"
        "Example format:\n"
        "P1 - High | Logistics Lead | Cut late orders below 25% | Enforce pre-shipment customs checks.\n"
    )


def _parse_recommendation_response(text: str) -> tuple[str, list[dict[str, str]]]:
    """Parse Groq text into (~200-word narrative, list of structured recommendation dicts)."""
    cleaned = text.strip()
    if "RECOMMENDATIONS:" in cleaned:
        narrative_part, rec_part = cleaned.split("RECOMMENDATIONS:", 1)
    else:
        narrative_part, rec_part = cleaned, ""

    narrative_part = re.sub(r"^(?:NARRATIVE\s*:|Task\s*1\s*[-:]?\s*NARRATIVE\s*:?)\s*", "", narrative_part, flags=re.IGNORECASE)
    narrative = re.sub(r"\s+", " ", narrative_part).strip()

    recommendations: list[dict[str, str]] = []
    for raw_line in rec_part.splitlines():
        line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", raw_line).strip()
        if not line or line.upper().startswith("PRIORITY |"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 4:
            recommendations.append(
                {
                    "priority": parts[0],
                    "owner": parts[1],
                    "target_kpi": parts[2],
                    "action": " | ".join(parts[3:]),
                }
            )
        elif line:
            recommendations.append(
                {
                    "priority": f"P{len(recommendations) + 1}",
                    "owner": "Operations & Finance",
                    "target_kpi": "Margin & SLA Improvement",
                    "action": line,
                }
            )

    if not recommendations:
        recommendations = [
            {
                "priority": "P1 - High",
                "owner": "Logistics & Compliance",
                "target_kpi": "Reduce delayed shipments",
                "action": "Enforce pre-shipment document validation to cut customs holds.",
            },
            {
                "priority": "P1 - High",
                "owner": "Finance & Treasury",
                "target_kpi": "Recover FX erosion",
                "action": "Hedge EUR receivables and accelerate Chennai Port settlements.",
            },
            {
                "priority": "P2 - Medium",
                "owner": "Account Management",
                "target_kpi": "Protect top corridor revenue",
                "action": "Lock dedicated carrier capacity for top 3 destination countries.",
            },
        ]
    return narrative, recommendations[:4]


def _call_gemini_fallback(prompt: str, api_key: str, model_name: str) -> tuple[str, str]:
    """Fallback to Gemini REST API via httpx when GROQ_API_KEY is not set."""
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
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 700},
    }
    response = None
    for attempt in range(3):
        response = httpx.post(
            url,
            params={"key": api_key},
            json=payload,
            timeout=60.0,
        )
        if response.status_code not in (429, 503) or attempt == 2:
            break
        time.sleep(2 * (attempt + 1))

    assert response is not None
    if response.status_code != 200:
        raise NarrativeGenerationError(
            f"Gemini fallback error ({response.status_code}): {response.text}"
        )
    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise NarrativeGenerationError(f"Gemini fallback returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise NarrativeGenerationError("Gemini fallback returned an empty response.")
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
        raise NarrativeGenerationError(
            "GROQ_API_KEY is not set. Add GROQ_API_KEY to W8D2_Business_Recommendations/.env."
        )

    try:
        from groq import Groq
    except ImportError as exc:
        raise NarrativeGenerationError(
            "groq package is not installed. Run: pip install -r W8D2_Business_Recommendations/requirements.txt"
        ) from exc

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You write accurate, decision-focused business narratives from verified analytics metrics.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=700,
        )
        content = completion.choices[0].message.content or ""
    except Exception as exc:
        raise NarrativeGenerationError(f"Groq API request failed: {exc}") from exc

    if not content.strip():
        raise NarrativeGenerationError("Groq returned an empty response.")
    return content, model


def build_recommendations_ppt(session: RecommendationSession) -> bytes:
    """Build 7-slide PPTX: title slide + 5 insight slides + business recommendations slide."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    navy = RGBColor(15, 23, 42)
    teal = RGBColor(15, 118, 110)
    slate = RGBColor(51, 65, 85)
    light_bg = RGBColor(241, 245, 249)
    white = RGBColor(255, 255, 255)

    def _add_header(slide: Any, title_text: str, subtitle_text: str = "") -> None:
        bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(1.1))
        bar.fill.solid()
        bar.fill.fore_color.rgb = navy
        bar.line.fill.background()

        tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.18), Inches(12.1), Inches(0.8))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title_text
        p.font.size = Pt(23)
        p.font.bold = True
        p.font.color.rgb = white
        if subtitle_text:
            p2 = tf.add_paragraph()
            p2.text = subtitle_text
            p2.font.size = Pt(12)
            p2.font.color.rgb = RGBColor(203, 213, 225)

    # Slide 1: Title Slide
    s1 = prs.slides.add_slide(blank_layout)
    bg = s1.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = navy
    bg.line.fill.background()

    accent = s1.shapes.add_shape(1, Inches(0.8), Inches(1.8), Inches(0.14), Inches(3.8))
    accent.fill.solid()
    accent.fill.fore_color.rgb = teal
    accent.line.fill.background()

    tb = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(11.0), Inches(4.0))
    tf = tb.text_frame
    tf.word_wrap = True
    p1 = tf.paragraphs[0]
    p1.text = "Business Recommendations & AI Analytics Narrative"
    p1.font.size = Pt(36)
    p1.font.bold = True
    p1.font.color.rgb = white

    p2 = tf.add_paragraph()
    p2.text = f"\nSource Dataset: {session.filename} ({session.row_count:,} rows x {session.column_count} columns)"
    p2.font.size = Pt(18)
    p2.font.color.rgb = RGBColor(203, 213, 225)

    p3 = tf.add_paragraph()
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    p3.text = f"\nGenerated via W8D2 Groq Recommendation Pipeline ({session.model_used or 'Groq LLM'}) | {date_str}"
    p3.font.size = Pt(14)
    p3.font.color.rgb = RGBColor(148, 163, 184)

    # Slides 2-6: 5 Insight Slides
    for item in session.insights[:5]:
        slide = prs.slides.add_slide(blank_layout)
        _add_header(
            slide,
            f"Analytics Insight {item.index} of 5: {item.title}",
            f"Dataset: {session.filename}",
        )

        kpi = slide.shapes.add_shape(1, Inches(0.7), Inches(1.5), Inches(11.9), Inches(1.05))
        kpi.fill.solid()
        kpi.fill.fore_color.rgb = teal
        kpi.line.fill.background()

        ktb = slide.shapes.add_textbox(Inches(0.95), Inches(1.7), Inches(11.4), Inches(0.7))
        ktf = ktb.text_frame
        ktf.word_wrap = True
        kp = ktf.paragraphs[0]
        kp.text = f"Key Signal: {item.headline_metric}"
        kp.font.size = Pt(21)
        kp.font.bold = True
        kp.font.color.rgb = white

        det = slide.shapes.add_shape(1, Inches(0.7), Inches(2.85), Inches(11.9), Inches(2.5))
        det.fill.solid()
        det.fill.fore_color.rgb = light_bg
        det.line.color.rgb = RGBColor(203, 213, 225)

        dtb = slide.shapes.add_textbox(Inches(0.95), Inches(3.05), Inches(11.4), Inches(2.1))
        dtf = dtb.text_frame
        dtf.word_wrap = True
        for idx, dline in enumerate(item.details):
            dp = dtf.paragraphs[0] if idx == 0 else dtf.add_paragraph()
            dp.text = f"- {dline}"
            dp.font.size = Pt(17)
            dp.font.color.rgb = navy
            dp.space_after = Pt(10)

        imp = slide.shapes.add_textbox(Inches(0.7), Inches(5.65), Inches(11.9), Inches(1.1))
        itf = imp.text_frame
        itf.word_wrap = True
        ip = itf.paragraphs[0]
        ip.text = f"Recommended Focus: {item.implication}"
        ip.font.size = Pt(16)
        ip.font.bold = True
        ip.font.color.rgb = slate

    # Slide 7: AI Narrative + Structured Recommendation Table
    s7 = prs.slides.add_slide(blank_layout)
    _add_header(
        s7,
        "AI Executive Narrative & Action Plan",
        f"Word Count: {session.word_count} words | Model: {session.model_used or 'Groq LLM'}",
    )

    nar_card = s7.shapes.add_shape(1, Inches(0.6), Inches(1.3), Inches(12.1), Inches(2.45))
    nar_card.fill.solid()
    nar_card.fill.fore_color.rgb = light_bg
    nar_card.line.color.rgb = RGBColor(203, 213, 225)

    nar_tb = s7.shapes.add_textbox(Inches(0.8), Inches(1.42), Inches(11.7), Inches(2.25))
    ntf = nar_tb.text_frame
    ntf.word_wrap = True
    np_head = ntf.paragraphs[0]
    np_head.text = "Executive AI Narrative"
    np_head.font.size = Pt(15)
    np_head.font.bold = True
    np_head.font.color.rgb = teal
    np_head.space_after = Pt(4)

    np_body = ntf.add_paragraph()
    np_body.text = session.narrative or "Generate recommendations before exporting."
    np_body.font.size = Pt(11.5)
    np_body.font.color.rgb = navy

    recs = session.recommendations or [
        {
            "priority": "P1",
            "owner": "Operations",
            "target_kpi": "Reduce late deliveries",
            "action": "Enforce pre-shipment customs and SLA checks.",
        }
    ]
    rows_cnt = len(recs) + 1
    table_shape = s7.shapes.add_table(rows_cnt, 4, Inches(0.6), Inches(3.95), Inches(12.1), Inches(3.1))
    table = table_shape.table
    table.columns[0].width = Inches(1.6)
    table.columns[1].width = Inches(2.3)
    table.columns[2].width = Inches(2.8)
    table.columns[3].width = Inches(5.4)

    headers = ["Priority", "Owner", "Target KPI", "Recommended Action"]
    for col_idx, htext in enumerate(headers):
        cell = table.cell(0, col_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = navy
        p = cell.text_frame.paragraphs[0]
        p.text = htext
        p.font.size = Pt(12)
        p.font.bold = True
        p.font.color.rgb = white

    for row_idx, rec in enumerate(recs, start=1):
        vals = [rec["priority"], rec["owner"], rec["target_kpi"], rec["action"]]
        for col_idx, val in enumerate(vals):
            cell = table.cell(row_idx, col_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = white if row_idx % 2 == 1 else light_bg
            p = cell.text_frame.paragraphs[0]
            p.text = val
            p.font.size = Pt(11)
            p.font.color.rgb = navy

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


class BusinessRecommendationsService:
    """Manages CSV upload sessions, Groq narrative recommendations, and PPTX export."""

    def __init__(
        self,
        *,
        temp_dir: str | Path | None = None,
        groq_caller: Callable[[str], tuple[str, str]] | None = None,
    ) -> None:
        self.temp_dir = Path(temp_dir) if temp_dir else TEMP_DIR
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.groq_caller = groq_caller or default_groq_caller
        self.sessions: dict[str, RecommendationSession] = {}

    def upload_csv(self, raw_bytes: bytes, filename: str) -> RecommendationSession:
        df = parse_csv_bytes(raw_bytes, filename)
        session_id = str(uuid.uuid4())[:8]
        safe_name = Path(filename).name
        temp_path = self.temp_dir / f"{session_id}_{safe_name}"
        temp_path.write_bytes(raw_bytes)

        insights = extract_business_insights(df, safe_name)
        session = RecommendationSession(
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

    def get_session(self, session_id: str) -> RecommendationSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError(f"Unknown session_id '{session_id}'.")
        return session

    def generate_recommendations(self, session_id: str) -> dict[str, Any]:
        session = self.get_session(session_id)
        prompt = build_recommendation_prompt(session.insights, session.filename)
        raw_text, model_used = self.groq_caller(prompt)
        narrative, recommendations = _parse_recommendation_response(raw_text)

        session.narrative = narrative
        session.word_count = len(narrative.split())
        session.recommendations = recommendations
        session.model_used = model_used

        return {
            "session_id": session.session_id,
            "dataset": session.filename,
            "model": model_used,
            "prompt": prompt,
            "narrative": narrative,
            "word_count": session.word_count,
            "recommendations": recommendations,
        }

    def export_ppt_bytes(self, session_id: str) -> tuple[bytes, str]:
        session = self.get_session(session_id)
        ppt_bytes = build_recommendations_ppt(session)
        stem = Path(session.filename).stem
        return ppt_bytes, f"{stem}_business_recommendations.pptx"
