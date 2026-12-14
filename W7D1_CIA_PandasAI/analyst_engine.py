"""Core CSV upload, PandasAI query engine, and manual Pandas ground-truth helpers."""

from __future__ import annotations

import io
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from dotenv import load_dotenv

from error_logger import QueryErrorLogger


class CSVValidationError(ValueError):
    """Raised when an uploaded or local CSV fails schema/content validation."""


class EmptyQueryError(ValueError):
    """Raised when a user submits an empty or whitespace-only natural-language query."""


class SessionNotFoundError(KeyError):
    """Raised when a query references an unknown CSV upload session ID."""


class PandasAIQueryError(RuntimeError):
    """Raised when PandasAI fails to configure an LLM or execute a query."""


@dataclass
class CSVDatasetSession:
    """In-memory session holding an uploaded CSV DataFrame and its metadata."""

    session_id: str
    filename: str
    dataframe: pd.DataFrame
    row_count: int
    column_count: int
    columns: list[str]
    dtypes: dict[str, str]
    sample_rows: list[dict[str, Any]] = field(default_factory=list)


def validate_and_load_csv_bytes(
    raw_bytes: bytes,
    filename: str,
    *,
    max_size_mb: float = 25.0,
) -> pd.DataFrame:
    """Validate raw uploaded CSV bytes and return a cleaned Pandas DataFrame."""
    if not filename or not filename.lower().endswith(".csv"):
        raise CSVValidationError(f"Only .csv files are supported; got '{filename}'.")
    if not raw_bytes or not raw_bytes.strip():
        raise CSVValidationError(f"Uploaded file '{filename}' is empty.")

    size_mb = len(raw_bytes) / (1024 * 1024)
    if size_mb > max_size_mb:
        raise CSVValidationError(
            f"File '{filename}' ({size_mb:.2f} MB) exceeds {max_size_mb:.1f} MB limit."
        )

    last_err: Exception | None = None
    df: pd.DataFrame | None = None
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            text = raw_bytes.decode(encoding)
            df = pd.read_csv(io.StringIO(text))
            break
        except Exception as exc:  # pragma: no cover - fallback encoding path
            last_err = exc

    if df is None:
        raise CSVValidationError(f"Unable to parse CSV '{filename}': {last_err}")

    df.columns = [str(col).strip() for col in df.columns]
    if df.empty or len(df.columns) == 0:
        raise CSVValidationError(f"CSV '{filename}' has headers but 0 data rows.")
    return df


def load_csv_file(csv_path: str | Path) -> pd.DataFrame:
    """Load and validate a local CSV file from disk."""
    path = Path(csv_path)
    if not path.exists():
        raise CSVValidationError(f"CSV file not found: {path}")
    return validate_and_load_csv_bytes(path.read_bytes(), path.name)


def _build_gemini_llm(api_key: str, model_name: str) -> Any:
    """Create a PandasAI-compatible Gemini LLM using GEMINI_MODEL (supports 'gemini/' prefix)."""
    from pandasai.llm.base import BaseGoogle
    import requests

    clean_model = model_name.strip()
    if clean_model.startswith("gemini/"):
        clean_model = clean_model.split("/", 1)[1]
    if clean_model.startswith("models/"):
        clean_model = clean_model.split("/", 1)[1]
    if not clean_model:
        clean_model = "gemini-2.5-flash"

    class _GeminiRESTLLM(BaseGoogle):
        model: str = clean_model
        api_key_value: str = api_key

        @property
        def type(self) -> str:
            return "google-gemini"

        def _generate_text(self, prompt: str, memory: Any = None) -> str:
            self._validate()
            updated_prompt = self.prepend_system_prompt(prompt, memory)
            self.last_prompt = str(updated_prompt)

            if os.getenv("USE_LITELLM", "").lower() == "true":
                import litellm

                resp = litellm.completion(
                    model=model_name,
                    messages=[{"role": "user", "content": self.last_prompt}],
                    api_key=self.api_key_value,
                    temperature=self.temperature or 0.0,
                )
                return resp.choices[0].message.content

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
                raise PandasAIQueryError(
                    f"Gemini API error ({response.status_code}) for model '{self.model}': {response.text}"
                )
            data = response.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise PandasAIQueryError(f"Gemini returned no candidates: {data}")
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(part.get("text", "") for part in parts)

    return _GeminiRESTLLM()


def _resolve_pandasai_llm() -> Any:
    """Instantiate the configured PandasAI LLM backend from environment variables."""
    pkg_dir = Path(__file__).resolve().parent
    load_dotenv(pkg_dir / ".env")
    # Fallback to W5D1_PandasAI/.env if present on disk
    w5d1_env = pkg_dir.parent / "W5D1_PandasAI" / ".env"
    if w5d1_env.exists():
        load_dotenv(w5d1_env, override=False)

    provider = os.getenv("LLM_PROVIDER", "").strip().lower()

    def _build_bamboo() -> Any | None:
        key = os.getenv("PANDASAI_API_KEY", "").strip()
        if not key:
            return None
        from pandasai.llm import BambooLLM

        return BambooLLM(api_key=key)

    def _build_openai() -> Any | None:
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key or key == "your_api_key_here":
            return None
        from pandasai.llm import OpenAI

        return OpenAI(api_token=key)

    def _build_gemini() -> Any | None:
        key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        if not key:
            return None
        model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        return _build_gemini_llm(key, model_name)

    builders = {
        "pandasai": _build_bamboo,
        "openai": _build_openai,
        "gemini": _build_gemini,
        "google": _build_gemini,
    }

    if provider in builders:
        selected = builders[provider]()
        if selected is not None:
            return selected

    for fallback_builder in (_build_bamboo, _build_gemini, _build_openai):
        llm = fallback_builder()
        if llm is not None:
            return llm

    raise PandasAIQueryError(
        "No LLM API key configured. Set PANDASAI_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY in W7D1_CIA_PandasAI/.env."
    )


def default_pandasai_runner(df: pd.DataFrame, question: str) -> tuple[Any, str | None]:
    """Execute a natural-language question using PandasAI SmartDataframe.

    Returns (answer, generated_code).
    """
    try:
        from pandasai import SmartDataframe
    except ImportError as exc:
        raise PandasAIQueryError(
            f"Failed to import PandasAI ({exc}). Run: pip install -r W7D1_CIA_PandasAI/requirements.txt"
        ) from exc

    llm = _resolve_pandasai_llm()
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
    generated_code = getattr(sdf, "last_code_executed", None)
    return answer, generated_code


def serialize_answer(value: Any) -> Any:
    """Convert Pandas/NumPy/PandasAI return values into JSON-safe Python primitives."""
    if isinstance(value, pd.DataFrame):
        return {
            "type": "dataframe",
            "rows": len(value),
            "columns": list(value.columns),
            "preview": value.head(10).to_dict(orient="records"),
        }
    if isinstance(value, pd.Series):
        return {
            "type": "series",
            "name": value.name,
            "values": {str(k): serialize_answer(v) for k, v in value.head(20).items()},
        }
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, (dict, list, str, int, float, bool)) or value is None:
        return value
    return str(value)


class CIAPandasAIAnalyst:
    """Manages CSV upload sessions, natural-language queries, and error logging."""

    def __init__(
        self,
        *,
        error_logger: QueryErrorLogger | None = None,
        query_runner: Callable[[pd.DataFrame, str], tuple[Any, str | None]] | None = None,
    ) -> None:
        self.error_logger = error_logger or QueryErrorLogger()
        self.query_runner = query_runner or default_pandasai_llm_or_runner()
        self.sessions: dict[str, CSVDatasetSession] = {}

    def register_csv_bytes(self, raw_bytes: bytes, filename: str) -> CSVDatasetSession:
        """Validate uploaded CSV bytes and create an active query session."""
        try:
            df = validate_and_load_csv_bytes(raw_bytes, filename)
        except CSVValidationError as exc:
            self.error_logger.log_error(
                stage="csv_upload",
                error_type="CSVValidationError",
                message=str(exc),
                dataset_name=filename,
                exc=exc,
            )
            raise

        session_id = str(uuid.uuid4())[:8]
        session = CSVDatasetSession(
            session_id=session_id,
            filename=filename,
            dataframe=df,
            row_count=len(df),
            column_count=len(df.columns),
            columns=list(df.columns),
            dtypes={col: str(dtype) for col, dtype in df.dtypes.items()},
            sample_rows=df.head(5).fillna("").to_dict(orient="records"),
        )
        self.sessions[session_id] = session
        return session

    def register_csv_file(self, csv_path: str | Path) -> CSVDatasetSession:
        """Load a CSV file from disk and register it as a session."""
        path = Path(csv_path)
        if not path.exists():
            exc = CSVValidationError(f"CSV file not found: {path}")
            self.error_logger.log_error(
                stage="csv_upload",
                error_type="CSVValidationError",
                message=str(exc),
                dataset_name=str(path),
                exc=exc,
            )
            raise exc
        return self.register_csv_bytes(path.read_bytes(), path.name)

    def ask(self, session_id: str, question: str) -> dict[str, Any]:
        """Run a natural-language query against an uploaded CSV session with full error logging."""
        if not question or not question.strip():
            exc = EmptyQueryError("Query must be a non-empty natural language question.")
            self.error_logger.log_error(
                stage="query_validation",
                error_type="EmptyQueryError",
                message=str(exc),
                query=question,
                session_id=session_id,
                exc=exc,
            )
            raise exc

        session = self.sessions.get(session_id)
        if session is None:
            exc = SessionNotFoundError(f"Unknown CSV session_id '{session_id}'.")
            self.error_logger.log_error(
                stage="session_lookup",
                error_type="SessionNotFoundError",
                message=str(exc),
                query=question,
                session_id=session_id,
                exc=exc,
            )
            raise exc

        started = time.perf_counter()
        try:
            raw_answer, generated_code = self.query_runner(session.dataframe, question.strip())
            if raw_answer is None or (
                isinstance(raw_answer, str)
                and raw_answer.strip().lower().startswith("unfortunately, i was not able to answer")
            ):
                raise PandasAIQueryError(
                    f"PandasAI could not resolve query cleanly: {raw_answer}"
                )
        except Exception as exc:
            self.error_logger.log_error(
                stage="pandasai_execution",
                error_type=type(exc).__name__,
                message=str(exc),
                query=question,
                dataset_name=session.filename,
                session_id=session_id,
                exc=exc,
            )
            if isinstance(exc, PandasAIQueryError):
                raise
            raise PandasAIQueryError(f"PandasAI query failed: {exc}") from exc

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "session_id": session_id,
            "dataset": session.filename,
            "question": question.strip(),
            "answer": serialize_answer(raw_answer),
            "generated_code": generated_code,
            "latency_ms": elapsed_ms,
        }


def default_pandasai_llm_or_runner() -> Callable[[pd.DataFrame, str], tuple[Any, str | None]]:
    """Return the default PandasAI runner function."""
    return default_pandasai_runner


def compute_manual_pandas_ground_truth(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    """Compute exact manual Pandas answers for the 3 benchmark comparison questions."""
    # Question 1: Total realized revenue (INR) and average profit margin (%) across all export orders
    total_revenue_inr = round(float(df["order_value_inr_realized"].sum()), 2)
    avg_margin_pct = round(float(df["profit_margin_pct"].mean()), 2)

    # Question 2: Top 3 destination countries by total gross profit (INR)
    top3_countries_series = (
        df.groupby("destination_country")["gross_profit_inr"]
        .sum()
        .sort_values(ascending=False)
        .head(3)
        .round(2)
    )
    top3_countries = {k: float(v) for k, v in top3_countries_series.items()}

    # Question 3: Compliance exception rate (%) and average transit days for Exception Flagged orders
    flagged_df = df[df["compliance_status"] == "Exception Flagged"]
    exception_rate_pct = round(float((len(flagged_df) / len(df)) * 100), 2)
    flagged_avg_transit = round(float(flagged_df["transit_days"].mean()), 2)

    return {
        "q1_revenue_and_margin": {
            "question": (
                "What is the total realized order value in INR and the average profit margin percentage "
                "across all export orders?"
            ),
            "manual_pandas_code": (
                "round(df['order_value_inr_realized'].sum(), 2), "
                "round(df['profit_margin_pct'].mean(), 2)"
            ),
            "expected": {
                "total_realized_revenue_inr": total_revenue_inr,
                "average_profit_margin_pct": avg_margin_pct,
            },
        },
        "q2_top3_countries_gross_profit": {
            "question": (
                "Which are the top 3 destination countries by total gross_profit_inr, "
                "and what is each country's total gross profit?"
            ),
            "manual_pandas_code": (
                "df.groupby('destination_country')['gross_profit_inr']"
                ".sum().sort_values(ascending=False).head(3).round(2)"
            ),
            "expected": top3_countries,
        },
        "q3_compliance_exceptions_and_transit": {
            "question": (
                "What percentage of orders have compliance_status equal to 'Exception Flagged', "
                "and what is their average transit_days?"
            ),
            "manual_pandas_code": (
                "flagged = df[df['compliance_status'] == 'Exception Flagged']; "
                "round(len(flagged) / len(df) * 100, 2), round(flagged['transit_days'].mean(), 2)"
            ),
            "expected": {
                "exception_count": int(len(flagged_df)),
                "exception_rate_pct": exception_rate_pct,
                "flagged_avg_transit_days": flagged_avg_transit,
            },
        },
    }
