"""CSV session store, PandasAI query execution, and Plotly JSON chart builder."""

from __future__ import annotations

import io
import json
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import plotly.graph_objects as go
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV_PATH = BASE_DIR.parent / "da_b2b_orders.csv"
TEMP_SESSION_DIR = BASE_DIR / "temp_sessions"


class CSVUploadError(ValueError):
    """Raised when uploaded CSV content is invalid or empty."""


class QueryError(RuntimeError):
    """Raised when a query is empty, session is missing, or PandasAI fails."""


@dataclass
class UploadedSession:
    session_id: str
    filename: str
    temp_csv_path: Path
    dataframe: pd.DataFrame
    row_count: int
    column_count: int
    columns: list[str]
    dtypes: dict[str, str]
    preview_rows: list[dict[str, Any]]


def parse_csv_bytes(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Validate and parse CSV bytes with Pandas."""
    if not filename or not filename.lower().endswith(".csv"):
        raise CSVUploadError(f"Only .csv files are allowed, got '{filename}'.")
    if not raw_bytes or not raw_bytes.strip():
        raise CSVUploadError(f"Uploaded file '{filename}' is empty.")

    df = None
    last_err: Exception | None = None
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(io.StringIO(raw_bytes.decode(enc)))
            break
        except Exception as exc:
            last_err = exc

    if df is None:
        raise CSVUploadError(f"Could not parse '{filename}': {last_err}")

    df.columns = [str(col).strip() for col in df.columns]
    if df.empty or len(df.columns) == 0:
        raise CSVUploadError(f"CSV '{filename}' contains 0 data rows.")
    return df


def _build_gemini_llm(api_key: str, model_name: str) -> Any:
    """Create a PandasAI-compatible Gemini LLM using requests with retry on 429/503."""
    import requests
    from pandasai.llm.base import BaseGoogle

    clean_model = model_name.strip()
    if clean_model.startswith("gemini/"):
        clean_model = clean_model.split("/", 1)[1]
    if clean_model.startswith("models/"):
        clean_model = clean_model.split("/", 1)[1]
    if not clean_model:
        clean_model = "gemini-2.5-flash"

    class _GeminiLLM(BaseGoogle):
        model: str = clean_model
        api_key_value: str = api_key

        @property
        def type(self) -> str:
            return "google-gemini"

        def _generate_text(self, prompt: str, memory: Any = None) -> str:
            self._validate()
            updated_prompt = self.prepend_system_prompt(prompt, memory)
            self.last_prompt = str(updated_prompt)

            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent"
            )
            payload = {
                "contents": [{"parts": [{"text": self.last_prompt}]}],
                "generationConfig": {
                    "temperature": self.temperature if self.temperature is not None else 0.0,
                    "maxOutputTokens": self.max_output_tokens or 1000,
                },
            }
            response = None
            for attempt in range(3):
                response = requests.post(
                    url,
                    params={"key": self.api_key_value},
                    json=payload,
                    timeout=60,
                )
                if response.status_code not in (429, 503) or attempt == 2:
                    break
                time.sleep(2 * (attempt + 1))

            assert response is not None
            if response.status_code != 200:
                raise QueryError(
                    f"Gemini API error ({response.status_code}) for '{self.model}': {response.text}"
                )
            data = response.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise QueryError(f"Gemini returned no candidates: {data}")
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts)

    return _GeminiLLM()


def _resolve_llm() -> Any:
    """Resolve an LLM for PandasAI from environment variables or W5D1 fallback."""
    load_dotenv(BASE_DIR / ".env")
    w5d1_env = BASE_DIR.parent / "W5D1_PandasAI" / ".env"
    if w5d1_env.exists():
        load_dotenv(w5d1_env, override=False)

    provider = os.getenv("LLM_PROVIDER", "").strip().lower()

    bamboo_key = os.getenv("PANDASAI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()

    if provider == "pandasai" and bamboo_key:
        from pandasai.llm import BambooLLM

        return BambooLLM(api_key=bamboo_key)
    if provider == "openai" and openai_key and openai_key != "your_api_key_here":
        from pandasai.llm import OpenAI

        return OpenAI(api_token=openai_key)
    if provider in ("gemini", "google") and gemini_key:
        return _build_gemini_llm(gemini_key, os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))

    if bamboo_key:
        from pandasai.llm import BambooLLM

        return BambooLLM(api_key=bamboo_key)
    if gemini_key:
        return _build_gemini_llm(gemini_key, os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    if openai_key and openai_key != "your_api_key_here":
        from pandasai.llm import OpenAI

        return OpenAI(api_token=openai_key)

    raise QueryError(
        "No LLM API key configured. Set GEMINI_API_KEY, OPENAI_API_KEY, or PANDASAI_API_KEY."
    )


def default_pandasai_runner(df: pd.DataFrame, question: str) -> tuple[Any, str | None]:
    """Run natural-language question with PandasAI SmartDataframe."""
    from pandasai import SmartDataframe

    llm = _resolve_llm()
    sdf = SmartDataframe(
        df,
        config={
            "llm": llm,
            "save_charts": False,
            "enable_cache": False,
            "verbose": False,
        },
    )
    answer = sdf.chat(question)
    code = getattr(sdf, "last_code_executed", None)
    return answer, code


def _serialize_answer(value: Any) -> Any:
    """Convert PandasAI return values into JSON-safe values."""
    if isinstance(value, pd.DataFrame):
        return {
            "type": "dataframe",
            "rows": len(value),
            "columns": list(value.columns),
            "records": value.head(20).to_dict(orient="records"),
        }
    if isinstance(value, pd.Series):
        return {
            "type": "series",
            "name": str(value.name or "value"),
            "records": [
                {"label": str(k), "value": _serialize_answer(v)}
                for k, v in value.head(20).items()
            ],
        }
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, (dict, list, str, int, float, bool)) or value is None:
        return value
    return str(value)


def _derive_chart_dataframe(df: pd.DataFrame, raw_answer: Any, question: str) -> tuple[pd.DataFrame, str, str]:
    """Build a tidy 2-column DataFrame (label, value) and suggested chart type for Plotly JSON."""
    q_lower = question.lower()

    if isinstance(raw_answer, pd.DataFrame) and len(raw_answer.columns) >= 2 and not raw_answer.empty:
        text_cols = [c for c in raw_answer.columns if not pd.api.types.is_numeric_dtype(raw_answer[c])]
        num_cols = [c for c in raw_answer.columns if pd.api.types.is_numeric_dtype(raw_answer[c])]
        if num_cols:
            label_col = text_cols[0] if text_cols else raw_answer.columns[0]
            value_col = num_cols[0]
            chart_df = raw_answer[[label_col, value_col]].head(12).copy()
            chart_df.columns = ["label", "value"]
            chart_df["label"] = chart_df["label"].astype(str)
            chart_df["value"] = pd.to_numeric(chart_df["value"], errors="coerce").fillna(0.0).round(2)
            chart_kind = "line" if any(k in q_lower for k in ("month", "trend", "date")) else "bar"
            return chart_df, chart_kind, str(value_col)

    if isinstance(raw_answer, pd.Series) and not raw_answer.empty:
        chart_df = raw_answer.head(12).reset_index()
        chart_df.columns = ["label", "value"]
        chart_df["label"] = chart_df["label"].astype(str)
        chart_df["value"] = pd.to_numeric(chart_df["value"], errors="coerce").fillna(0.0).round(2)
        chart_kind = "doughnut" if "share" in q_lower or "status" in q_lower else "bar"
        return chart_df, chart_kind, str(raw_answer.name or "value")

    # Fallback: derive a chart from the uploaded dataset matching keywords in the question
    if "order_date" in df.columns and "order_value_inr_realized" in df.columns and any(
        k in q_lower for k in ("month", "trend", "time")
    ):
        temp = df.copy()
        temp["month"] = pd.to_datetime(temp["order_date"], errors="coerce").dt.to_period("M").astype(str)
        grouped = (
            temp.groupby("month", as_index=False)["order_value_inr_realized"]
            .sum()
            .sort_values("month")
            .head(14)
        )
        grouped.columns = ["label", "value"]
        grouped["value"] = grouped["value"].round(2)
        return grouped, "line", "order_value_inr_realized"

    # Generic fallback: pick the first low-cardinality categorical column and first numeric column
    cat_cols = [
        c for c in df.columns
        if not pd.api.types.is_numeric_dtype(df[c]) and 2 <= df[c].nunique() <= 30
    ]
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]

    chosen_cat = next((c for c in cat_cols if c.lower() in q_lower), None)
    if chosen_cat is None and cat_cols:
        for hint, col in (
            ("port", "origin_port"),
            ("country", "destination_country"),
            ("countries", "destination_country"),
            ("mode", "shipping_mode"),
            ("status", "shipment_status"),
            ("currency", "settlement_currency"),
        ):
            if hint in q_lower and col in df.columns:
                chosen_cat = col
                break
    if chosen_cat is None and cat_cols:
        chosen_cat = cat_cols[0]

    chosen_num = next((c for c in num_cols if c.lower() in q_lower), None)
    if chosen_num is None and num_cols:
        for hint, col in (
            ("profit", "gross_profit_inr"),
            ("fx", "fx_gain_loss_inr"),
            ("revenue", "order_value_inr_realized"),
            ("cost", "shipping_cost_inr"),
            ("transit", "transit_days"),
        ):
            if hint in q_lower and col in df.columns:
                chosen_num = col
                break
    if chosen_num is None and num_cols:
        chosen_num = num_cols[0]

    if chosen_cat and chosen_num:
        agg_fn = "mean" if any(k in q_lower for k in ("average", "avg", "mean")) else "sum"
        grouped = (
            df.groupby(chosen_cat, as_index=False)[chosen_num]
            .agg(agg_fn)
            .sort_values(chosen_num, ascending=False)
            .head(10)
        )
        grouped.columns = ["label", "value"]
        grouped["label"] = grouped["label"].astype(str)
        grouped["value"] = grouped["value"].round(2)
        chart_kind = "doughnut" if "status" in q_lower else "bar"
        return grouped, chart_kind, f"{agg_fn}({chosen_num})"

    if chosen_cat:
        counts = df[chosen_cat].astype(str).value_counts().head(10).reset_index()
        counts.columns = ["label", "value"]
        return counts, "bar", "count"

    # Single-number fallback if dataset has only numeric columns
    summary = pd.DataFrame(
        {"label": [str(c) for c in num_cols[:6]], "value": [round(float(df[c].mean()), 2) for c in num_cols[:6]]}
    )
    return summary, "bar", "mean"


def build_plotly_json(df: pd.DataFrame, raw_answer: Any, question: str) -> dict[str, Any]:
    """Generate Plotly JSON (data + layout) with plain JSON lists for Chart.js consumption."""
    chart_df, chart_kind, metric_label = _derive_chart_dataframe(df, raw_answer, question)
    title = re.sub(r"\s+", " ", question.strip())[:80]
    labels = [str(v) for v in chart_df["label"].tolist()]
    values = [float(v) for v in chart_df["value"].tolist()]

    if chart_kind == "line":
        trace = go.Scatter(x=labels, y=values, mode="lines+markers", name=metric_label)
    elif chart_kind == "doughnut":
        trace = go.Pie(labels=labels, values=values, hole=0.4, name=metric_label)
    else:
        trace = go.Bar(x=labels, y=values, name=metric_label)

    fig = go.Figure(data=[trace])
    fig.update_layout(title=title, xaxis_title="Category", yaxis_title=metric_label)
    plotly_spec = json.loads(fig.to_json())
    plotly_spec["chart_hint"] = chart_kind
    plotly_spec["metric_label"] = metric_label
    return plotly_spec


class CIADataAnalystService:
    """Manages temp CSV sessions and PandasAI + Plotly JSON query responses."""

    def __init__(
        self,
        *,
        temp_dir: str | Path | None = None,
        query_runner: Callable[[pd.DataFrame, str], tuple[Any, str | None]] | None = None,
    ) -> None:
        self.temp_dir = Path(temp_dir) if temp_dir else TEMP_SESSION_DIR
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.query_runner = query_runner or default_pandasai_runner
        self.sessions: dict[str, UploadedSession] = {}

    def upload_csv(self, raw_bytes: bytes, filename: str) -> UploadedSession:
        df = parse_csv_bytes(raw_bytes, filename)
        session_id = str(uuid.uuid4())[:8]
        safe_name = Path(filename).name
        temp_path = self.temp_dir / f"{session_id}_{safe_name}"
        temp_path.write_bytes(raw_bytes)

        session = UploadedSession(
            session_id=session_id,
            filename=safe_name,
            temp_csv_path=temp_path,
            dataframe=df,
            row_count=len(df),
            column_count=len(df.columns),
            columns=list(df.columns),
            dtypes={col: str(dtype) for col, dtype in df.dtypes.items()},
            preview_rows=df.head(5).fillna("").to_dict(orient="records"),
        )
        self.sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> UploadedSession:
        session = self.sessions.get(session_id)
        if session is not None:
            return session
        raise QueryError(f"Unknown session_id '{session_id}'. Upload a CSV first.")

    def query(self, session_id: str, question: str) -> dict[str, Any]:
        if not question or not question.strip():
            raise QueryError("Question cannot be empty.")

        session = self.get_session(session_id)
        started = time.perf_counter()
        raw_answer, generated_code = self.query_runner(session.dataframe, question.strip())
        if raw_answer is None or (
            isinstance(raw_answer, str)
            and raw_answer.strip().lower().startswith("unfortunately, i was not able to answer")
        ):
            raise QueryError(f"PandasAI could not answer query: {raw_answer}")

        plotly_json = build_plotly_json(session.dataframe, raw_answer, question.strip())
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

        return {
            "session_id": session_id,
            "dataset": session.filename,
            "question": question.strip(),
            "answer": _serialize_answer(raw_answer),
            "generated_code": generated_code,
            "plotly_json": plotly_json,
            "latency_ms": elapsed_ms,
        }
