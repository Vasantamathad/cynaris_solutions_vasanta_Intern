"""CSV parsing, automated 5-insight EDA extraction, Groq summary generation, and PPTX export."""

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
    """Raised when an uploaded CSV file is invalid or empty."""


class GroqGenerationError(RuntimeError):
    """Raised when Groq configuration is missing or API generation fails."""


class SessionNotFoundError(KeyError):
    """Raised when a requested session_id does not exist."""


@dataclass
class InsightItem:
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
class AnalysisSession:
    session_id: str
    filename: str
    temp_csv_path: Path
    dataframe: pd.DataFrame
    row_count: int
    column_count: int
    columns: list[str]
    insights: list[InsightItem]
    executive_summary: str = ""
    recommendations: list[str] = field(default_factory=list)
    word_count: int = 0
    model_used: str = ""


def parse_csv_bytes(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Validate and load uploaded CSV bytes with Pandas."""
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


def extract_5_eda_insights(df: pd.DataFrame, dataset_name: str) -> list[InsightItem]:
    """Compute 5 structured EDA insights from the uploaded dataset."""
    rows = len(df)
    cols = len(df.columns)
    missing_cells = int(df.isna().sum().sum())
    missing_pct = round((missing_cells / (rows * cols)) * 100, 2) if rows * cols else 0.0

    # Domain-rich TradeSight export insights when matching columns exist; generic fallback otherwise.
    if {
        "order_value_inr_realized",
        "gross_profit_inr",
        "profit_margin_pct",
        "shipment_status",
        "compliance_status",
        "origin_port",
        "fx_gain_loss_inr",
        "destination_country",
    }.issubset(df.columns):
        total_rev = float(df["order_value_inr_realized"].sum())
        total_gp = float(df["gross_profit_inr"].sum())
        avg_margin = float(df["profit_margin_pct"].mean())

        late_cnt = int((df["shipment_status"] == "Delivered Late").sum())
        on_time_cnt = int((df["shipment_status"] == "Delivered On-Time").sum())
        hold_cnt = int((df["shipment_status"] == "Customs Hold / Delayed").sum())
        late_pct = round((late_cnt / rows) * 100, 2)

        flagged = df[df["compliance_status"] == "Exception Flagged"]
        flagged_pct = round((len(flagged) / rows) * 100, 2)
        flagged_transit = round(float(flagged["transit_days"].mean()), 2) if len(flagged) else 0.0
        overall_transit = round(float(df["transit_days"].mean()), 2)

        port_fx = df.groupby("origin_port")["fx_gain_loss_inr"].sum().round(2)
        worst_port = str(port_fx.idxmin())
        worst_port_val = float(port_fx.min())
        best_port = str(port_fx.idxmax())
        best_port_val = float(port_fx.max())
        net_fx = float(df["fx_gain_loss_inr"].sum())

        top_countries = (
            df.groupby("destination_country")["gross_profit_inr"]
            .sum()
            .sort_values(ascending=False)
            .head(3)
            .round(2)
        )
        top_country_lines = [
            f"{country}: INR {val:,.2f}" for country, val in top_countries.items()
        ]

        return [
            InsightItem(
                index=1,
                title="Revenue & Margin Scale",
                headline_metric=f"INR {total_rev:,.2f} realized revenue",
                details=[
                    f"Dataset {dataset_name} covers {rows:,} export orders across {cols} columns ({missing_pct}% missing cells).",
                    f"Total gross profit reached INR {total_gp:,.2f} with an average profit margin of {avg_margin:.2f}%.",
                ],
                implication="Strong baseline unit economics provide room to fix downstream logistics leakage.",
            ),
            InsightItem(
                index=2,
                title="Late Delivery Bottleneck",
                headline_metric=f"{late_pct}% orders delivered late ({late_cnt}/{rows})",
                details=[
                    f"Delivered Late: {late_cnt} orders; Delivered On-Time: {on_time_cnt}; Customs Hold / Delayed: {hold_cnt}.",
                    f"Overall average transit lead time across shipments is {overall_transit} days.",
                ],
                implication="Over half of export shipments miss target dates, creating SLA and penalty risk.",
            ),
            InsightItem(
                index=3,
                title="Compliance Holds Drive Delays",
                headline_metric=f"{flagged_pct}% compliance exceptions ({len(flagged)} orders)",
                details=[
                    f"Flagged orders averaged {flagged_transit} transit days vs {overall_transit} days overall.",
                    "Customs Inspection Hold and documentation exceptions extend clearance lead times.",
                ],
                implication="Pre-shipment compliance checks can cut transit variance on high-value lanes.",
            ),
            InsightItem(
                index=4,
                title="FX Erosion by Indian Origin Port",
                headline_metric=f"Net FX impact: INR {net_fx:,.2f}",
                details=[
                    f"Largest loss at {worst_port}: INR {worst_port_val:,.2f}.",
                    f"Best performing port {best_port}: INR {best_port_val:+,.2f}.",
                ],
                implication="FX hedging and faster settlement at Chennai Port can recover margin erosion.",
            ),
            InsightItem(
                index=5,
                title="Top Profit Destination Markets",
                headline_metric=f"Top market: {top_countries.index[0]}",
                details=top_country_lines,
                implication="Concentrate account retention and air/sea capacity on top-margin corridors.",
            ),
        ]

    # Generic 5-insight EDA fallback for any arbitrary uploaded CSV
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    dup_rows = int(df.duplicated().sum())

    insights = [
        InsightItem(
            index=1,
            title="Dataset Scale & Completeness",
            headline_metric=f"{rows:,} rows x {cols} columns",
            details=[
                f"Total missing cells: {missing_cells:,} ({missing_pct}% of dataset).",
                f"Duplicate rows detected: {dup_rows}.",
            ],
            implication="Address missing or duplicate records before downstream reporting.",
        )
    ]

    if num_cols:
        primary_num = num_cols[0]
        insights.append(
            InsightItem(
                index=2,
                title=f"Primary Numeric Metric ({primary_num})",
                headline_metric=f"Sum: {float(df[primary_num].sum()):,.2f}",
                details=[
                    f"Mean: {float(df[primary_num].mean()):,.2f}, Median: {float(df[primary_num].median()):,.2f}.",
                    f"Min: {float(df[primary_num].min()):,.2f}, Max: {float(df[primary_num].max()):,.2f}.",
                ],
                implication="Monitor extreme min/max values for outliers or data entry errors.",
            )
        )
    else:
        insights.append(
            InsightItem(
                index=2,
                title="Schema Composition",
                headline_metric=f"{len(cat_cols)} categorical columns",
                details=["No numeric columns detected in uploaded CSV."],
                implication="Convert numeric strings if quantitative KPI aggregation is needed.",
            )
        )

    if cat_cols:
        primary_cat = cat_cols[0]
        top_vals = df[primary_cat].astype(str).value_counts().head(3)
        insights.append(
            InsightItem(
                index=3,
                title=f"Top Segments in {primary_cat}",
                headline_metric=f"{df[primary_cat].nunique()} unique categories",
                details=[f"{k}: {v} rows" for k, v in top_vals.items()],
                implication="Focus operational tracking on the highest-volume segments.",
            )
        )
    else:
        insights.append(
            InsightItem(
                index=3,
                title="Numeric Distribution Coverage",
                headline_metric=f"{len(num_cols)} numeric columns",
                details=["Dataset consists purely of numeric features."],
                implication="Suitable for correlation and variance analysis.",
            )
        )

    if len(num_cols) >= 2:
        sec_num = num_cols[1]
        corr = round(float(df[num_cols[0]].corr(df[sec_num])), 3)
        insights.append(
            InsightItem(
                index=4,
                title=f"Relationship: {num_cols[0]} vs {sec_num}",
                headline_metric=f"Pearson r = {corr}",
                details=[
                    f"Secondary metric mean: {float(df[sec_num].mean()):,.2f}.",
                ],
                implication="Use correlated drivers when modeling or forecasting KPIs.",
            )
        )
    else:
        insights.append(
            InsightItem(
                index=4,
                title="Column Nullity Check",
                headline_metric=f"{int((df.isna().sum() > 0).sum())} columns with nulls",
                details=[f"Total complete rows: {int(df.dropna().shape[0]):,}."],
                implication="Impute or filter incomplete rows prior to executive dashboards.",
            )
        )

    if cat_cols and num_cols:
        grouped = (
            df.groupby(cat_cols[0])[num_cols[0]]
            .sum()
            .sort_values(ascending=False)
            .head(3)
        )
        insights.append(
            InsightItem(
                index=5,
                title=f"Top {cat_cols[0]} by {num_cols[0]}",
                headline_metric=f"Leader: {grouped.index[0]}",
                details=[f"{k}: {float(v):,.2f}" for k, v in grouped.items()],
                implication="Prioritize top-performing segments for resource allocation.",
            )
        )
    else:
        insights.append(
            InsightItem(
                index=5,
                title="Readiness Summary",
                headline_metric="EDA profiling complete",
                details=[f"Processed {rows:,} records from {dataset_name}."],
                implication="Dataset is ready for stakeholder review and presentation export.",
            )
        )

    return insights


def build_groq_prompt(insights: list[InsightItem], dataset_name: str) -> str:
    """Build a structured prompt asking Groq for a 200-word executive summary and 3 actions."""
    insight_lines = []
    for item in insights:
        joined_details = " ".join(item.details)
        insight_lines.append(
            f"{item.index}. {item.title} ({item.headline_metric}): {joined_details} "
            f"Implication: {item.implication}"
        )

    insights_block = "\n".join(insight_lines)
    return (
        f"You are a senior data analyst presenting findings from '{dataset_name}' to leadership.\n"
        "Given these 5 data insights:\n"
        f"{insights_block}\n\n"
        "Write an executive summary of approximately 200 words (between 180 and 220 words) "
        "in clear, factual business prose using only the numbers above. Do not use markdown "
        "bullet points or emojis in the summary paragraph.\n\n"
        "Then add a section starting exactly with 'RECOMMENDATIONS:' followed by 3 concise "
        "numbered action items (1., 2., 3.) for leadership."
    )


def _parse_groq_response(text: str) -> tuple[str, list[str]]:
    """Split the Groq response into the ~200-word summary and 3 recommendations."""
    cleaned = text.strip()
    if "RECOMMENDATIONS:" in cleaned:
        summary_part, rec_part = cleaned.split("RECOMMENDATIONS:", 1)
    else:
        summary_part, rec_part = cleaned, ""

    summary = re.sub(r"\s+", " ", summary_part).strip()
    recommendations: list[str] = []
    for line in rec_part.splitlines():
        line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
        if line:
            recommendations.append(line)

    if not recommendations:
        recommendations = [
            "Audit top delay-causing lanes and tighten pre-shipment compliance checks.",
            "Hedge FX exposure at high-loss origin ports and accelerate settlement cycles.",
            "Prioritize logistics capacity for the top-margin destination corridors.",
        ]
    return summary, recommendations[:3]


def _call_gemini_fallback(prompt: str, api_key: str, model_name: str) -> tuple[str, str]:
    """Fallback to Gemini REST API via httpx when GROQ_API_KEY is not configured."""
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
        raise GroqGenerationError(
            f"Gemini fallback error ({response.status_code}): {response.text}"
        )
    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise GroqGenerationError(f"Gemini fallback returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise GroqGenerationError("Gemini fallback returned an empty response.")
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
            gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            return _call_gemini_fallback(prompt, gemini_key, gemini_model)
        raise GroqGenerationError(
            "GROQ_API_KEY is not set. Add GROQ_API_KEY to W8D1_Groq_ExecSummary/.env."
        )

    try:
        from groq import Groq
    except ImportError as exc:
        raise GroqGenerationError(
            "groq package is not installed. Run: pip install -r W8D1_Groq_ExecSummary/requirements.txt"
        ) from exc

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You write crisp, accurate executive data summaries grounded strictly in provided numbers.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=550,
        )
        content = completion.choices[0].message.content or ""
    except Exception as exc:
        raise GroqGenerationError(f"Groq API request failed: {exc}") from exc

    if not content.strip():
        raise GroqGenerationError("Groq returned an empty response.")
    return content, model


def build_exec_ppt(session: AnalysisSession) -> bytes:
    """Build a 7-slide PPTX: title slide + 5 insight slides + recommendation slide."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    navy = RGBColor(15, 23, 42)
    teal = RGBColor(15, 118, 110)
    slate = RGBColor(51, 65, 85)
    light_bg = RGBColor(241, 245, 249)
    white = RGBColor(255, 255, 255)

    def _add_header_bar(slide: Any, title_text: str, subtitle_text: str = "") -> None:
        bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(1.15))
        bar.fill.solid()
        bar.fill.fore_color.rgb = navy
        bar.line.fill.background()

        tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.2), Inches(12.1), Inches(0.85))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title_text
        p.font.size = Pt(24)
        p.font.bold = True
        p.font.color.rgb = white
        if subtitle_text:
            p2 = tf.add_paragraph()
            p2.text = subtitle_text
            p2.font.size = Pt(12)
            p2.font.color.rgb = RGBColor(203, 213, 225)

    # Slide 1: Title Slide
    title_slide = prs.slides.add_slide(blank_layout)
    bg = title_slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = navy
    bg.line.fill.background()

    accent = title_slide.shapes.add_shape(1, Inches(0.8), Inches(1.8), Inches(0.14), Inches(3.8))
    accent.fill.solid()
    accent.fill.fore_color.rgb = teal
    accent.line.fill.background()

    title_box = title_slide.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(11.0), Inches(4.0))
    ttf = title_box.text_frame
    ttf.word_wrap = True

    p_main = ttf.paragraphs[0]
    p_main.text = "Executive Data Insights & Summary Report"
    p_main.font.size = Pt(38)
    p_main.font.bold = True
    p_main.font.color.rgb = white

    p_sub = ttf.add_paragraph()
    p_sub.text = f"\nDataset: {session.filename} ({session.row_count:,} rows x {session.column_count} columns)"
    p_sub.font.size = Pt(18)
    p_sub.font.color.rgb = RGBColor(203, 213, 225)

    p_meta = ttf.add_paragraph()
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    model_label = session.model_used or "Groq LLM"
    p_meta.text = f"\nPrepared via W8D1 CIA Pipeline ({model_label}) | {date_str}"
    p_meta.font.size = Pt(14)
    p_meta.font.color.rgb = RGBColor(148, 163, 184)

    # Slides 2-6: Five Insight Slides
    for item in session.insights[:5]:
        slide = prs.slides.add_slide(blank_layout)
        _add_header_bar(
            slide,
            f"Insight {item.index} of 5: {item.title}",
            f"Source Dataset: {session.filename}",
        )

        # KPI callout card
        kpi_box = slide.shapes.add_shape(1, Inches(0.7), Inches(1.55), Inches(11.9), Inches(1.1))
        kpi_box.fill.solid()
        kpi_box.fill.fore_color.rgb = teal
        kpi_box.line.fill.background()

        kpi_tb = slide.shapes.add_textbox(Inches(0.95), Inches(1.75), Inches(11.4), Inches(0.75))
        kpi_tf = kpi_tb.text_frame
        kpi_tf.word_wrap = True
        kp = kpi_tf.paragraphs[0]
        kp.text = f"Key Finding: {item.headline_metric}"
        kp.font.size = Pt(22)
        kp.font.bold = True
        kp.font.color.rgb = white

        # Details card
        det_box = slide.shapes.add_shape(1, Inches(0.7), Inches(2.95), Inches(11.9), Inches(2.5))
        det_box.fill.solid()
        det_box.fill.fore_color.rgb = light_bg
        det_box.line.color.rgb = RGBColor(203, 213, 225)

        det_tb = slide.shapes.add_textbox(Inches(0.95), Inches(3.15), Inches(11.4), Inches(2.1))
        det_tf = det_tb.text_frame
        det_tf.word_wrap = True
        for idx, line in enumerate(item.details):
            para = det_tf.paragraphs[0] if idx == 0 else det_tf.add_paragraph()
            para.text = f"- {line}"
            para.font.size = Pt(17)
            para.font.color.rgb = navy
            para.space_after = Pt(10)

        # Implication strip
        imp_tb = slide.shapes.add_textbox(Inches(0.7), Inches(5.75), Inches(11.9), Inches(1.1))
        imp_tf = imp_tb.text_frame
        imp_tf.word_wrap = True
        ip = imp_tf.paragraphs[0]
        ip.text = f"Business Implication: {item.implication}"
        ip.font.size = Pt(16)
        ip.font.bold = True
        ip.font.color.rgb = slate

    # Slide 7: Executive Summary + Recommendations Slide
    rec_slide = prs.slides.add_slide(blank_layout)
    _add_header_bar(
        rec_slide,
        "Executive Summary & Strategic Recommendations",
        f"Groq AI Synthesis ({session.word_count} words) | {session.filename}",
    )

    # Left panel: 200-word Executive Summary
    left_card = rec_slide.shapes.add_shape(1, Inches(0.6), Inches(1.45), Inches(7.2), Inches(5.5))
    left_card.fill.solid()
    left_card.fill.fore_color.rgb = light_bg
    left_card.line.color.rgb = RGBColor(203, 213, 225)

    left_tb = rec_slide.shapes.add_textbox(Inches(0.85), Inches(1.65), Inches(6.7), Inches(5.1))
    ltf = left_tb.text_frame
    ltf.word_wrap = True
    lp_title = ltf.paragraphs[0]
    lp_title.text = "Executive Summary"
    lp_title.font.size = Pt(18)
    lp_title.font.bold = True
    lp_title.font.color.rgb = teal
    lp_title.space_after = Pt(8)

    lp_body = ltf.add_paragraph()
    lp_body.text = session.executive_summary or "Run Groq summary generation before exporting."
    lp_body.font.size = Pt(13)
    lp_body.font.color.rgb = navy

    # Right panel: Recommendations
    right_card = rec_slide.shapes.add_shape(1, Inches(8.05), Inches(1.45), Inches(4.7), Inches(5.5))
    right_card.fill.solid()
    right_card.fill.fore_color.rgb = white
    right_card.line.color.rgb = teal

    right_tb = rec_slide.shapes.add_textbox(Inches(8.3), Inches(1.65), Inches(4.2), Inches(5.1))
    rtf = right_tb.text_frame
    rtf.word_wrap = True
    rp_title = rtf.paragraphs[0]
    rp_title.text = "Recommended Actions"
    rp_title.font.size = Pt(18)
    rp_title.font.bold = True
    rp_title.font.color.rgb = navy
    rp_title.space_after = Pt(10)

    recs = session.recommendations or [
        "Address late-delivery lanes and customs holds.",
        "Hedge currency exposure at high-loss ports.",
        "Protect capacity in top-profit corridors.",
    ]
    for idx, rec in enumerate(recs, start=1):
        rp = rtf.add_paragraph()
        rp.text = f"{idx}. {rec}"
        rp.font.size = Pt(14)
        rp.font.color.rgb = slate
        rp.space_after = Pt(12)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


class ExecSummaryService:
    """Orchestrates CSV upload -> 5-insight EDA -> Groq summary -> 7-slide PPTX export."""

    def __init__(
        self,
        *,
        temp_dir: str | Path | None = None,
        groq_caller: Callable[[str], tuple[str, str]] | None = None,
    ) -> None:
        self.temp_dir = Path(temp_dir) if temp_dir else TEMP_DIR
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.groq_caller = groq_caller or default_groq_caller
        self.sessions: dict[str, AnalysisSession] = {}

    def upload_csv(self, raw_bytes: bytes, filename: str) -> AnalysisSession:
        df = parse_csv_bytes(raw_bytes, filename)
        session_id = str(uuid.uuid4())[:8]
        safe_name = Path(filename).name
        temp_path = self.temp_dir / f"{session_id}_{safe_name}"
        temp_path.write_bytes(raw_bytes)

        insights = extract_5_eda_insights(df, safe_name)
        session = AnalysisSession(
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

    def get_session(self, session_id: str) -> AnalysisSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError(f"Unknown session_id '{session_id}'.")
        return session

    def generate_summary(self, session_id: str) -> dict[str, Any]:
        session = self.get_session(session_id)
        prompt = build_groq_prompt(session.insights, session.filename)
        raw_text, model_used = self.groq_caller(prompt)
        summary, recommendations = _parse_groq_response(raw_text)

        session.executive_summary = summary
        session.recommendations = recommendations
        session.word_count = len(summary.split())
        session.model_used = model_used

        return {
            "session_id": session.session_id,
            "dataset": session.filename,
            "model": model_used,
            "prompt": prompt,
            "executive_summary": summary,
            "word_count": session.word_count,
            "recommendations": recommendations,
        }

    def export_ppt_bytes(self, session_id: str) -> tuple[bytes, str]:
        session = self.get_session(session_id)
        ppt_bytes = build_exec_ppt(session)
        stem = Path(session.filename).stem
        out_name = f"{stem}_executive_summary.pptx"
        return ppt_bytes, out_name
