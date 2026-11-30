"""
W5D1: PandasAI – Natural Language to DataFrame Operations

Loads the Indian Startup Funding dataset, inspects and cleans it, runs 10
natural-language queries via PandasAI (if configured), compares 3 selected
queries against conventional Pandas calculations, and logs all operations and
errors safely without exposing API keys.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv

# Resolve project paths relative to the project root (W5D1_PandasAI/)
BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "indian_startup_funding.csv"
RESULTS_DIR = BASE_DIR / "results"
LOGS_DIR = BASE_DIR / "logs"
ERROR_LOG_FILE = LOGS_DIR / "error_log.txt"
DATASET_SUMMARY_FILE = RESULTS_DIR / "dataset_summary.csv"
PANDASAI_TXT_FILE = RESULTS_DIR / "pandasai_answers.txt"
PANDASAI_CSV_FILE = RESULTS_DIR / "pandasai_answers.csv"
COMPARISON_CSV_FILE = RESULTS_DIR / "comparison_results.csv"
COMPARISON_REPORT_FILE = RESULTS_DIR / "comparison_report.md"

# Ten meaningful natural-language questions tailored to the actual dataset columns
NATURAL_LANGUAGE_QUERIES: list[str] = [
    "How many startups are present in the dataset?",
    "Which city has the highest number of startups?",
    "Which industry received the highest total funding?",
    "What is the average funding amount?",
    "Which startup received the highest funding?",
    "What are the top 5 most funded startups?",
    "Which investment type is most common?",
    "Which year recorded the highest funding?",
    "Which cities have the most startup activity?",
    "What are the top 5 industries based on total funding?",
]

# Three 1-based query indices chosen for PandasAI vs Manual Pandas comparison
COMPARISON_QUERY_INDICES: tuple[int, int, int] = (1, 3, 5)

# Spelling and formatting normalizations observed in the Indian Startup Funding CSV
CITY_NORMALIZATION_MAP: dict[str, str] = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "gurugram": "Gurgaon",
    "gurgaon": "Gurgaon",
    "nw delhi": "New Delhi",
    "new delhi": "New Delhi",
    "ahemadabad": "Ahmedabad",
    "ahemdabad": "Ahmedabad",
    "ahmedabad": "Ahmedabad",
    "kolkatta": "Kolkata",
    "kolkata": "Kolkata",
    "bhubneswar": "Bhubaneswar",
    "bhubaneswar": "Bhubaneswar",
    "kormangala": "Koramangala",
}

INDUSTRY_NORMALIZATION_MAP: dict[str, str] = {
    "ecommerce": "E-Commerce",
    "e-commerce": "E-Commerce",
    "ecommece": "E-Commerce",
    "fintech": "FinTech",
    "fin-tech": "FinTech",
    "fiinance": "Finance",
    "edtech": "EdTech",
    "ed-tech": "EdTech",
    "saas": "SaaS",
}

INVESTMENT_TYPE_NORMALIZATION_MAP: dict[str, str] = {
    "privateequity": "Private Equity",
    "private equity": "Private Equity",
    "private equity round": "Private Equity Round",
    "seed / angle funding": "Seed / Angel Funding",
    "seed/angel funding": "Seed / Angel Funding",
    "seed/ angel funding": "Seed / Angel Funding",
    "seed / angel funding": "Seed / Angel Funding",
    "seed funding": "Seed Funding",
    "debt-funding": "Debt Funding",
    "debt funding": "Debt Funding",
}

RAW_TO_CLEAN_COLUMNS: dict[str, str] = {
    "sr no": "sr_no",
    "date dd/mm/yyyy": "date",
    "startup name": "startup_name",
    "industry vertical": "industry_vertical",
    "subvertical": "sub_vertical",
    "city location": "city_location",
    "investors name": "investors_name",
    "investmentntype": "investment_type",
    "investment type": "investment_type",
    "amount in usd": "amount_usd",
    "remarks": "remarks",
}

PLACEHOLDER_KEYS = {"", "your_api_key_here", "your-openai-api-key-here", "none", "null"}


def sanitize_sensitive_text(text: str, secret_keys: list[str | None] | str | None = None) -> str:
    """Redact API keys (OpenAI sk-..., Gemini AQ./AIza..., and explicit secrets) from text."""
    if not text:
        return ""
    sanitized = str(text)
    keys = [secret_keys] if isinstance(secret_keys, (str, type(None))) else list(secret_keys)
    for key in keys:
        if key and key.strip().lower() not in PLACEHOLDER_KEYS:
            sanitized = sanitized.replace(key.strip(), "[REDACTED_API_KEY]")
    # Redact OpenAI (sk-...) and Google Gemini (AQ.... / AIza...) key patterns
    sanitized = re.sub(r"sk-[A-Za-z0-9_\-]{10,}", "[REDACTED_API_KEY]", sanitized)
    sanitized = re.sub(r"AQ\.[A-Za-z0-9_\-]{10,}", "[REDACTED_API_KEY]", sanitized)
    sanitized = re.sub(r"AIza[A-Za-z0-9_\-]{10,}", "[REDACTED_API_KEY]", sanitized)
    return sanitized


class SensitiveKeyFilter(logging.Filter):
    """Logging filter that strips accidental API key values from log records."""

    def __init__(self, secret_keys: list[str | None] | None = None) -> None:
        super().__init__()
        self.secret_keys = secret_keys or []

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_sensitive_text(record.msg, self.secret_keys)
        if record.args:
            record.args = tuple(
                sanitize_sensitive_text(str(arg), self.secret_keys) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


def configure_logging(
    log_file: Path = ERROR_LOG_FILE, secret_keys: list[str | None] | None = None
) -> logging.Logger:
    """Configure file and console logging with timestamps and secret redaction."""
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("w5d1_pandasai")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    key_filter = SensitiveKeyFilter(secret_keys=secret_keys)

    file_handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(key_filter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(key_filter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def load_dataset(file_path: Path, logger: logging.Logger) -> pd.DataFrame:
    """Load the CSV dataset safely with encoding fallback and empty checks."""
    if not isinstance(file_path, Path):
        raise TypeError("file_path must be a pathlib.Path instance.")

    if not file_path.exists() or not file_path.is_file():
        logger.error("Dataset file not found at: %s", file_path)
        raise FileNotFoundError(
            f"Dataset file not found at '{file_path}'. "
            "Place 'indian_startup_funding.csv' inside the 'data/' directory."
        )

    df: pd.DataFrame | None = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            df = pd.read_csv(file_path, encoding=encoding)
            logger.info("Loaded dataset from '%s' using encoding '%s'.", file_path, encoding)
            break
        except UnicodeDecodeError:
            logger.warning("Failed decoding '%s' with '%s'; trying fallback.", file_path, encoding)
        except pd.errors.EmptyDataError as exc:
            logger.error("Dataset file '%s' contains no columns or rows: %s", file_path, exc)
            raise ValueError(f"Dataset file '{file_path}' is empty.") from exc
        except Exception as exc:
            logger.error("Unexpected error reading '%s': %s", file_path, exc)
            raise

    if df is None or df.empty or len(df.columns) == 0:
        logger.error("Loaded dataset '%s' is empty (0 rows or 0 columns).", file_path)
        raise ValueError(f"Dataset '{file_path}' is empty.")

    logger.info("Raw dataset shape: %d rows x %d columns.", df.shape[0], df.shape[1])
    return df


def _clean_text_value(value: Any) -> Any:
    """Decode literal escaped byte sequences and normalize whitespace/placeholders."""
    if pd.isna(value):
        return pd.NA

    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "na"}:
        return pd.NA

    # Fix literal escaped UTF-8 sequences present in the raw CSV (e.g., \xc2\xa0, \xe2\x80\x99)
    text = (
        text.replace("\\xc2\\xa0", " ")
        .replace("\xc2\xa0", " ")
        .replace("\\xe2\\x80\\x99", "'")
        .replace("\\xe2\\x80\\x98", "'")
        .replace("\\xe2\\x80\\x9c", '"')
        .replace("\\xe2\\x80\\x9d", '"')
        .replace("\\xc3\\x98", "O")
        .replace("\\xc3\\xa9", "e")
        .replace("\\xc3\\xaf", "i")
        .replace("\\n", " ")
        .replace("\\'", "'")
    )
    text = re.sub(r"\s+", " ", text).strip().strip('"').rstrip(",").strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "na"}:
        return pd.NA
    return text


def _normalize_mapped_category(series: pd.Series, mapping: dict[str, str]) -> pd.Series:
    """Normalize category text values using a case-insensitive lookup mapping."""
    cleaned = series.map(_clean_text_value)
    return cleaned.map(lambda v: mapping.get(v.lower(), v) if isinstance(v, str) else v)


def _parse_amount_usd(value: Any) -> float:
    """Convert raw funding amount strings (including Indian commas) to float USD."""
    cleaned = _clean_text_value(value)
    if pd.isna(cleaned):
        return float("nan")

    text = str(cleaned).lower()
    if any(token in text for token in ("undisclosed", "unknown", "na")):
        return float("nan")

    # Keep only digits and decimal point
    numeric_str = re.sub(r"[^0-9.]", "", text)
    if not numeric_str or numeric_str.count(".") > 1:
        return float("nan")

    try:
        return float(numeric_str)
    except ValueError:
        return float("nan")


def _parse_funding_date(series: pd.Series) -> pd.Series:
    """Clean known malformed date strings and parse dd/mm/yyyy dates."""
    def fix_date_text(value: Any) -> Any:
        cleaned = _clean_text_value(value)
        if pd.isna(cleaned):
            return pd.NA
        text = str(cleaned).replace(".", "/").replace("//", "/")
        # Fix missing slash before year, e.g. 05/072018 -> 05/07/2018
        text = re.sub(r"^(\d{1,2}/\d{1,2})(\d{4})$", r"\1/\2", text)
        # Fix 3-digit year typo, e.g. 01/07/015 -> 01/07/2015
        text = re.sub(r"/0(\d{2})$", r"/20\1", text)
        return text

    fixed = series.map(fix_date_text)
    return pd.to_datetime(fixed, dayfirst=True, errors="coerce")


def clean_dataset(df: pd.DataFrame, logger: logging.Logger) -> pd.DataFrame:
    """Validate, standardize, and clean the Indian Startup Funding DataFrame."""
    if not isinstance(df, pd.DataFrame):
        logger.error("clean_dataset expected a pandas DataFrame, received %s.", type(df).__name__)
        raise TypeError("Input must be a pandas DataFrame.")
    if df.empty:
        logger.error("Cannot clean an empty DataFrame.")
        raise ValueError("Cannot clean an empty DataFrame.")

    cleaned = df.copy()

    # Standardize column names (collapsing double spaces and fixing known typos)
    renamed_cols: dict[str, str] = {}
    for col in cleaned.columns:
        normalized_key = re.sub(r"\s+", " ", str(col).strip().lower())
        renamed_cols[col] = RAW_TO_CLEAN_COLUMNS.get(
            normalized_key,
            re.sub(r"[^a-z0-9]+", "_", normalized_key).strip("_"),
        )
    cleaned = cleaned.rename(columns=renamed_cols)

    if "sr_no" in cleaned.columns:
        cleaned["sr_no"] = pd.to_numeric(cleaned["sr_no"], errors="coerce").astype("Int64")

    if "startup_name" in cleaned.columns:
        cleaned["startup_name"] = cleaned["startup_name"].map(_clean_text_value)

    if "sub_vertical" in cleaned.columns:
        cleaned["sub_vertical"] = cleaned["sub_vertical"].map(_clean_text_value)

    if "investors_name" in cleaned.columns:
        cleaned["investors_name"] = cleaned["investors_name"].map(_clean_text_value)

    if "remarks" in cleaned.columns:
        cleaned["remarks"] = cleaned["remarks"].map(_clean_text_value)

    if "city_location" in cleaned.columns:
        cleaned["city_location"] = _normalize_mapped_category(
            cleaned["city_location"], CITY_NORMALIZATION_MAP
        )

    if "industry_vertical" in cleaned.columns:
        cleaned["industry_vertical"] = _normalize_mapped_category(
            cleaned["industry_vertical"], INDUSTRY_NORMALIZATION_MAP
        )

    if "investment_type" in cleaned.columns:
        cleaned["investment_type"] = _normalize_mapped_category(
            cleaned["investment_type"], INVESTMENT_TYPE_NORMALIZATION_MAP
        )

    if "amount_usd" in cleaned.columns:
        cleaned["amount_usd"] = cleaned["amount_usd"].map(_parse_amount_usd)
        missing_amounts = int(cleaned["amount_usd"].isna().sum())
        logger.warning(
            "Funding amount parsing: %d rows have undisclosed/missing/non-numeric USD amounts (stored as NaN).",
            missing_amounts,
        )

    if "date" in cleaned.columns:
        cleaned["date"] = _parse_funding_date(cleaned["date"])
        cleaned["year"] = cleaned["date"].dt.year.astype("Int64")
        invalid_dates = int(cleaned["date"].isna().sum())
        if invalid_dates > 0:
            logger.warning("Date parsing: %d rows could not be parsed to a valid date.", invalid_dates)

    duplicate_count = int(cleaned.duplicated().sum())
    if duplicate_count > 0:
        cleaned = cleaned.drop_duplicates().reset_index(drop=True)
        logger.info("Removed %d exact duplicate rows during cleaning.", duplicate_count)
    else:
        logger.info("No exact duplicate rows found in cleaned dataset.")

    logger.info("Cleaned dataset shape: %d rows x %d columns.", cleaned.shape[0], cleaned.shape[1])
    return cleaned


def inspect_dataset(
    raw_df: pd.DataFrame,
    cleaned_df: pd.DataFrame,
    summary_output_path: Path,
    logger: logging.Logger,
) -> pd.DataFrame:
    """Inspect raw and cleaned datasets, print summary, and export dataset_summary.csv."""
    summary_output_path.parent.mkdir(parents=True, exist_ok=True)

    raw_dups = int(raw_df.duplicated().sum())
    cleaned_dups = int(cleaned_df.duplicated().sum())

    print("\n" + "=" * 70)
    print("DATASET INSPECTION SUMMARY")
    print("=" * 70)
    print(f"Raw Shape       : {raw_df.shape[0]} rows x {raw_df.shape[1]} columns")
    print(f"Raw Duplicates  : {raw_dups}")
    print(f"Raw Columns     : {list(raw_df.columns)}")
    print("\nRaw Data Types:")
    print(raw_df.dtypes.to_string())
    print("\nRaw Missing Values:")
    print(raw_df.isna().sum().to_string())
    print("\nSample Records (First 5 Raw Rows):")
    print(raw_df.head(5).to_string(index=False))

    print("\n" + "-" * 70)
    print(f"Cleaned Shape      : {cleaned_df.shape[0]} rows x {cleaned_df.shape[1]} columns")
    print(f"Cleaned Duplicates : {cleaned_dups}")
    print(f"Cleaned Columns    : {list(cleaned_df.columns)}")
    print("\nCleaned Missing Values:")
    print(cleaned_df.isna().sum().to_string())
    print("=" * 70 + "\n")

    rows: list[dict[str, Any]] = []
    total_rows = len(cleaned_df)
    for col in cleaned_df.columns:
        non_null = int(cleaned_df[col].notna().sum())
        missing = int(cleaned_df[col].isna().sum())
        missing_pct = round((missing / total_rows) * 100, 2) if total_rows else 0.0
        unique_vals = int(cleaned_df[col].nunique(dropna=True))
        samples = [str(v) for v in cleaned_df[col].dropna().head(3).tolist()]
        rows.append(
            {
                "column_name": col,
                "dtype": str(cleaned_df[col].dtype),
                "total_rows": total_rows,
                "non_null_count": non_null,
                "missing_count": missing,
                "missing_percent": missing_pct,
                "unique_count": unique_vals,
                "raw_duplicate_rows": raw_dups,
                "sample_values": " | ".join(samples),
            }
        )

    summary_df = pd.DataFrame(rows)
    summary_df.to_csv(summary_output_path, index=False, encoding="utf-8")
    logger.info("Saved dataset summary to '%s'.", summary_output_path)
    return summary_df


def _is_configured_key(value: str | None) -> bool:
    """Return True when an API key is non-empty and not a placeholder."""
    return bool(value and value.strip().lower() not in PLACEHOLDER_KEYS)


def initialize_pandasai(
    df: pd.DataFrame,
    api_key: str | None,
    logger: logging.Logger,
    gemini_api_key: str | None = None,
    gemini_model: str = "gemini/gemini-3.5-flash-lite",
) -> tuple[Any, str]:
    """Initialize PandasAI using Gemini (LiteLLM) or OpenAI if configured."""
    if _is_configured_key(gemini_api_key):
        clean_gemini_key = str(gemini_api_key).strip()
        model_name = gemini_model.strip() if gemini_model and gemini_model.strip() else "gemini/gemini-3.5-flash-lite"
        os.environ["GEMINI_API_KEY"] = clean_gemini_key
        try:
            import litellm
            import pandasai as pai
            from pandasai_litellm.litellm import LiteLLM

            # Prevent LiteLLM from hanging or burning the 5 RPM free-tier quota on rapid internal retries
            litellm.num_retries = 0
            llm = LiteLLM(
                model=model_name,
                api_key=clean_gemini_key,
                num_retries=0,
                timeout=30,
            )
            pai.config.set({"llm": llm, "save_charts": False, "verbose": False, "max_retries": 1})
            pai_df = pai.DataFrame(df)
            logger.info("Initialized PandasAI v3 backend with LiteLLM (%s).", model_name)
            return pai_df, f"pandasai_v3_litellm ({model_name})"
        except ImportError as exc:
            safe_msg = sanitize_sensitive_text(str(exc), [clean_gemini_key])
            logger.error(
                "Missing pandasai-litellm dependency (%s). Run 'pip install -r requirements.txt'.",
                safe_msg,
            )
            return None, "init_error: missing pandasai-litellm (run pip install -r requirements.txt)"
        except Exception as exc:
            safe_msg = sanitize_sensitive_text(str(exc), [clean_gemini_key])
            logger.error("Failed to initialize PandasAI Gemini/LiteLLM backend: %s", safe_msg)
            return None, f"init_error: {safe_msg}"

    if not _is_configured_key(api_key):
        logger.warning(
            "Neither GEMINI_API_KEY nor OPENAI_API_KEY is configured in .env. "
            "PandasAI natural-language execution is unavailable; manual Pandas analysis will still run."
        )
        return None, "unavailable_missing_key"

    clean_key = str(api_key).strip()
    os.environ["OPENAI_API_KEY"] = clean_key

    # Attempt PandasAI v3 API first (pandasai + pandasai_openai)
    try:
        import pandasai as pai
        from pandasai_openai import OpenAI as PandasAIOpenAIV3

        llm = PandasAIOpenAIV3(api_token=clean_key)
        pai.config.set({"llm": llm, "save_charts": False, "verbose": False})
        pai_df = pai.DataFrame(df)
        logger.info("Initialized PandasAI v3 backend (pandasai_openai.OpenAI).")
        return pai_df, "pandasai_v3"
    except ImportError:
        logger.info("PandasAI v3 extension not active; checking PandasAI v2 SmartDataframe API.")
    except Exception as exc:
        safe_msg = sanitize_sensitive_text(str(exc), [clean_key])
        logger.error("Failed to initialize PandasAI v3 backend: %s", safe_msg)
        return None, f"init_error: {safe_msg}"

    # Fallback to PandasAI v2 API (SmartDataframe + pandasai.llm.OpenAI)
    try:
        from pandasai import SmartDataframe
        from pandasai.llm import OpenAI as PandasAIOpenAIV2

        llm = PandasAIOpenAIV2(api_token=clean_key, temperature=0)
        sdf = SmartDataframe(
            df,
            config={
                "llm": llm,
                "verbose": False,
                "save_charts": False,
                "max_retries": 3,
            },
        )
        logger.info("Initialized PandasAI v2 backend (SmartDataframe).")
        return sdf, "pandasai_v2"
    except Exception as exc:
        safe_msg = sanitize_sensitive_text(str(exc), [clean_key])
        logger.error("Failed to initialize PandasAI backend: %s", safe_msg)
        return None, f"init_error: {safe_msg}"


def execute_pandasai_query(
    pai_obj: Any,
    backend_mode: str,
    query_number: int,
    question: str,
    logger: logging.Logger,
    api_key: list[str | None] | str | None = None,
) -> dict[str, Any]:
    """Execute a single natural-language query with comprehensive error handling."""
    if not isinstance(question, str) or not question.strip():
        error_msg = "Invalid query: question must be a non-empty string."
        logger.error("Query %d failed validation: %s", query_number, error_msg)
        return {
            "query_number": query_number,
            "question": str(question),
            "pandasai_answer": "N/A",
            "status": "FAILED",
            "error": error_msg,
        }

    if pai_obj is None:
        reason = (
            "LLM API key is not configured in .env."
            if backend_mode == "unavailable_missing_key"
            else f"PandasAI backend unavailable ({backend_mode})."
        )
        logger.warning("Query %d skipped/unavailable: %s", query_number, reason)
        return {
            "query_number": query_number,
            "question": question,
            "pandasai_answer": "Unavailable (API key not configured)",
            "status": "UNAVAILABLE",
            "error": reason,
        }

    status = "FAILED"
    answer_text = "N/A"
    error_text = ""
    max_attempts = 3 if "litellm" in backend_mode else 1

    for attempt in range(1, max_attempts + 1):
        try:
            logger.info(
                "Executing PandasAI Query %d (attempt %d/%d): %s",
                query_number,
                attempt,
                max_attempts,
                question,
            )
            raw_response = pai_obj.chat(question)

            if raw_response is None or (isinstance(raw_response, str) and not raw_response.strip()):
                raise ValueError("LLM returned an empty or None response.")

            if isinstance(raw_response, pd.DataFrame):
                answer_text = raw_response.to_string(index=False)
            elif isinstance(raw_response, pd.Series):
                answer_text = raw_response.to_string()
            else:
                answer_text = sanitize_sensitive_text(str(raw_response).strip(), api_key)

            status = "SUCCESS"
            error_text = ""
            logger.info("Query %d completed successfully.", query_number)
            break

        except (ConnectionError, TimeoutError) as exc:
            error_text = f"API connection/timeout error: {sanitize_sensitive_text(str(exc), api_key)}"
            logger.error("Query %d connection failure: %s", query_number, error_text)
            break
        except (TypeError, ValueError) as exc:
            error_text = f"Query/type/response error: {sanitize_sensitive_text(str(exc), api_key)}"
            logger.error("Query %d failed (%s): %s", query_number, type(exc).__name__, error_text)
            break
        except Exception as exc:
            error_type = type(exc).__name__
            safe_exc = sanitize_sensitive_text(str(exc), api_key)
            error_text = f"{error_type}: {safe_exc}"

            delay_match = re.search(r"retryDelay[\"']?\s*[:=]\s*[\"']?(\d+)", safe_exc)
            if not delay_match:
                delay_match = re.search(r"retry in (\d+)s", safe_exc, re.IGNORECASE)
            parsed_delay = int(delay_match.group(1)) if delay_match else 20

            is_daily_quota = (
                "PerDay" in safe_exc
                or "per day" in safe_exc.lower()
                or parsed_delay > 120
            )
            is_transient = (
                not is_daily_quota
                and (
                    error_type in {"RateLimitError", "ServiceUnavailableError"}
                    or any(code in safe_exc for code in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
                )
            )
            if is_transient and attempt < max_attempts:
                wait_seconds = min(max(parsed_delay + 2, 10), 45)
                logger.warning(
                    "Query %d hit transient %s; waiting %ds before retry %d/%d.",
                    query_number,
                    error_type,
                    wait_seconds,
                    attempt + 1,
                    max_attempts,
                )
                time.sleep(wait_seconds)
                continue

            logger.error("Query %d failed (%s): %s", query_number, error_type, error_text)
            break
        finally:
            if status != "SUCCESS" and not error_text:
                error_text = "Unknown query execution error."

    return {
        "query_number": query_number,
        "question": question,
        "pandasai_answer": answer_text,
        "status": status,
        "error": error_text if error_text else "None",
    }


def run_all_queries(
    pai_obj: Any,
    backend_mode: str,
    queries: list[str],
    txt_path: Path,
    csv_path: Path,
    logger: logging.Logger,
    api_key: list[str | None] | str | None = None,
) -> list[dict[str, Any]]:
    """Run all natural-language queries sequentially and save .txt and .csv reports."""
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    inter_query_delay = 5.0 if "litellm" in backend_mode else 0.0
    for idx, question in enumerate(queries, start=1):
        result = execute_pandasai_query(
            pai_obj=pai_obj,
            backend_mode=backend_mode,
            query_number=idx,
            question=question,
            logger=logger,
            api_key=api_key,
        )
        results.append(result)
        hit_daily_quota = "PerDay" in result.get("error", "") or "per day" in result.get("error", "").lower()
        if pai_obj is not None and inter_query_delay > 0 and idx < len(queries) and not hit_daily_quota:
            logger.info("Cooling down %.0fs before next Gemini query.", inter_query_delay)
            time.sleep(inter_query_delay)

    results_df = pd.DataFrame(results)
    results_df.to_csv(csv_path, index=False, encoding="utf-8")
    logger.info("Saved structured PandasAI query results to '%s'.", csv_path)

    lines = [
        "W5D1 - PandasAI Natural Language Query Results",
        f"Generated At : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Backend Mode : {backend_mode}",
        "=" * 70,
        "",
    ]
    for item in results:
        lines.extend(
            [
                f"Query #{item['query_number']}: {item['question']}",
                f"Status   : {item['status']}",
                f"Answer   : {item['pandasai_answer']}",
                f"Error    : {item['error']}",
                "-" * 70,
            ]
        )

    txt_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Saved readable PandasAI query results to '%s'.", txt_path)
    return results


def _format_usd(amount: float) -> str:
    """Format a float USD figure cleanly for reports."""
    if pd.isna(amount):
        return "N/A"
    return f"${amount:,.2f}"


def run_manual_pandas_analysis(df: pd.DataFrame, logger: logging.Logger) -> dict[str, Any]:
    """Compute exact benchmark answers using conventional Pandas operations."""
    if df.empty:
        raise ValueError("Cannot run manual Pandas analysis on an empty DataFrame.")

    logger.info("Running conventional Pandas analysis on cleaned dataset.")

    total_records = int(len(df))
    unique_startups_exact = int(df["startup_name"].dropna().nunique())
    unique_startups_ci = int(df["startup_name"].dropna().str.lower().nunique())

    city_counts = df["city_location"].dropna().value_counts()
    top_city = str(city_counts.index[0]) if not city_counts.empty else "N/A"
    top_city_count = int(city_counts.iloc[0]) if not city_counts.empty else 0

    industry_funding = (
        df.dropna(subset=["industry_vertical", "amount_usd"])
        .groupby("industry_vertical")["amount_usd"]
        .sum()
        .sort_values(ascending=False)
    )
    top_industry = str(industry_funding.index[0]) if not industry_funding.empty else "N/A"
    top_industry_total = float(industry_funding.iloc[0]) if not industry_funding.empty else float("nan")

    valid_amounts = df["amount_usd"].dropna()
    avg_funding = float(valid_amounts.mean()) if not valid_amounts.empty else float("nan")

    # Compare cumulative startup funding vs single-round maximum
    startup_totals = (
        df.dropna(subset=["startup_name", "amount_usd"])
        .groupby("startup_name")["amount_usd"]
        .sum()
        .sort_values(ascending=False)
    )
    top_startup_cumulative = str(startup_totals.index[0]) if not startup_totals.empty else "N/A"
    top_startup_cumulative_amt = (
        float(startup_totals.iloc[0]) if not startup_totals.empty else float("nan")
    )

    max_round_idx = df["amount_usd"].idxmax()
    top_single_round_startup = str(df.loc[max_round_idx, "startup_name"])
    top_single_round_amt = float(df.loc[max_round_idx, "amount_usd"])

    inv_counts = df["investment_type"].dropna().value_counts()
    most_common_inv_type = str(inv_counts.index[0]) if not inv_counts.empty else "N/A"
    most_common_inv_count = int(inv_counts.iloc[0]) if not inv_counts.empty else 0

    yearly_funding = (
        df.dropna(subset=["year", "amount_usd"])
        .groupby("year")["amount_usd"]
        .sum()
        .sort_values(ascending=False)
    )
    top_year = int(yearly_funding.index[0]) if not yearly_funding.empty else 0
    top_year_amt = float(yearly_funding.iloc[0]) if not yearly_funding.empty else float("nan")

    manual_results: dict[str, Any] = {
        "total_records": total_records,
        "unique_startups_exact": unique_startups_exact,
        "unique_startups_ci": unique_startups_ci,
        "top_city": top_city,
        "top_city_count": top_city_count,
        "top_5_cities": city_counts.head(5).to_dict(),
        "top_industry": top_industry,
        "top_industry_total": top_industry_total,
        "top_5_industries": industry_funding.head(5).to_dict(),
        "average_funding_usd": avg_funding,
        "valid_amount_count": int(len(valid_amounts)),
        "top_startup_cumulative": top_startup_cumulative,
        "top_startup_cumulative_amt": top_startup_cumulative_amt,
        "top_single_round_startup": top_single_round_startup,
        "top_single_round_amt": top_single_round_amt,
        "top_5_startups": startup_totals.head(5).to_dict(),
        "most_common_investment_type": most_common_inv_type,
        "most_common_investment_count": most_common_inv_count,
        "top_year": top_year,
        "top_year_amt": top_year_amt,
    }

    print("\n" + "=" * 70)
    print("MANUAL PANDAS ANALYSIS SUMMARY")
    print("=" * 70)
    print(f"1. Total Funding Rows / Unique Startups (case-insensitive): {total_records} rows / {unique_startups_ci} unique startups")
    print(f"2. Top City by Startup Activity : {top_city} ({top_city_count} deals)")
    print(f"3. Top Industry by Total Funding: {top_industry} ({_format_usd(top_industry_total)})")
    print(f"4. Average Funding Amount       : {_format_usd(avg_funding)} (across {len(valid_amounts)} disclosed deals)")
    print(
        f"5. Highest Funded Startup       : {top_startup_cumulative} ({_format_usd(top_startup_cumulative_amt)} cumulative); "
        f"Single largest round: {top_single_round_startup} ({_format_usd(top_single_round_amt)})"
    )
    print(f"7. Most Common Investment Type  : {most_common_inv_type} ({most_common_inv_count} deals)")
    print(f"8. Highest Funding Year         : {top_year} ({_format_usd(top_year_amt)})")
    print("=" * 70 + "\n")

    logger.info("Manual Pandas analysis completed successfully.")
    return manual_results


def _evaluate_query_match(
    query_num: int,
    pandasai_item: dict[str, Any],
    manual_results: dict[str, Any],
) -> tuple[str, str, str, str]:
    """
    Compare one PandasAI response with the corresponding Manual Pandas result.
    Returns (pandasai_str, manual_str, match_label, accuracy_notes).
    """
    status = pandasai_item.get("status", "UNKNOWN")
    ai_answer = str(pandasai_item.get("pandasai_answer", "N/A"))

    if query_num == 1:
        manual_str = (
            f"{manual_results['unique_startups_ci']} unique startup names "
            f"({manual_results['total_records']} total funding records)"
        )
        if status != "SUCCESS":
            return (
                ai_answer,
                manual_str,
                "Not Evaluated" if status == "UNAVAILABLE" else "No (Query Failed)",
                f"PandasAI did not return a live answer ({status}: {pandasai_item.get('error', '')}).",
            )
        numbers = [int(n.replace(",", "")) for n in re.findall(r"\b\d[\d,]*\b", ai_answer)]
        if manual_results["unique_startups_ci"] in numbers or manual_results["unique_startups_exact"] in numbers:
            return (
                ai_answer,
                manual_str,
                "Yes",
                "PandasAI counted unique startup names accurately.",
            )
        if manual_results["total_records"] in numbers:
            return (
                ai_answer,
                manual_str,
                "Partial",
                "PandasAI counted total dataset rows instead of distinct startup names (repeat rounds exist).",
            )
        return (
            ai_answer,
            manual_str,
            "No",
            "Numeric value in PandasAI answer did not match either unique startup count or total row count.",
        )

    if query_num == 3:
        top_ind = manual_results["top_industry"]
        top_ind_amt = _format_usd(manual_results["top_industry_total"])
        manual_str = f"{top_ind} ({top_ind_amt})"
        if status != "SUCCESS":
            return (
                ai_answer,
                manual_str,
                "Not Evaluated" if status == "UNAVAILABLE" else "No (Query Failed)",
                f"PandasAI did not return a live answer ({status}: {pandasai_item.get('error', '')}).",
            )
        if top_ind.lower() in ai_answer.lower():
            return (
                ai_answer,
                manual_str,
                "Yes",
                "PandasAI identified the same top-funded industry as Manual Pandas.",
            )
        return (
            ai_answer,
            manual_str,
            "No",
            "PandasAI returned a different industry or phrasing; verify grouping and NaN handling.",
        )

    # Query 5: Highest funded startup
    cum_name = manual_results["top_startup_cumulative"]
    cum_amt = _format_usd(manual_results["top_startup_cumulative_amt"])
    round_name = manual_results["top_single_round_startup"]
    round_amt = _format_usd(manual_results["top_single_round_amt"])
    manual_str = f"{cum_name} ({cum_amt} total) | Single round max: {round_name} ({round_amt})"

    if status != "SUCCESS":
        return (
            ai_answer,
            manual_str,
            "Not Evaluated" if status == "UNAVAILABLE" else "No (Query Failed)",
            f"PandasAI did not return a live answer ({status}: {pandasai_item.get('error', '')}).",
        )

    ai_lower = ai_answer.lower()
    if cum_name.lower() in ai_lower:
        return (
            ai_answer,
            manual_str,
            "Yes",
            "PandasAI aggregated funding across rounds by startup_name, matching cumulative Manual Pandas.",
        )
    if round_name.lower() in ai_lower:
        return (
            ai_answer,
            manual_str,
            "Partial",
            "PandasAI picked the single largest funding round instead of summing multiple rounds per startup.",
        )
    return (
        ai_answer,
        manual_str,
        "No",
        "PandasAI answer differed from both cumulative startup sum and single-round maximum.",
    )


def compare_results(
    pandasai_results: list[dict[str, Any]],
    manual_results: dict[str, Any],
    csv_path: Path,
    report_path: Path,
    logger: logging.Logger,
) -> pd.DataFrame:
    """Compare 3 selected queries between PandasAI and Manual Pandas and save reports."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    lookup = {item["query_number"]: item for item in pandasai_results}
    comparison_rows: list[dict[str, str]] = []

    for q_num in COMPARISON_QUERY_INDICES:
        item = lookup.get(
            q_num,
            {
                "query_number": q_num,
                "question": NATURAL_LANGUAGE_QUERIES[q_num - 1],
                "pandasai_answer": "N/A",
                "status": "FAILED",
                "error": "Query result missing.",
            },
        )
        ai_str, manual_str, match_label, notes = _evaluate_query_match(
            q_num, item, manual_results
        )
        comparison_rows.append(
            {
                "Question": item["question"],
                "PandasAI Result": ai_str,
                "Manual Pandas Result": manual_str,
                "Match": match_label,
                "Accuracy Notes": notes,
            }
        )

    comp_df = pd.DataFrame(comparison_rows)
    comp_df.to_csv(csv_path, index=False, encoding="utf-8")
    logger.info("Saved comparison results CSV to '%s'.", csv_path)

    table_lines = [
        "| Question | PandasAI Result | Manual Pandas Result | Match | Accuracy Notes |",
        "|---|---|---|---|---|",
    ]
    for row in comparison_rows:
        escaped = {
            k: str(v).replace("|", "\\|").replace("\n", " ") for k, v in row.items()
        }
        table_lines.append(
            f"| {escaped['Question']} | {escaped['PandasAI Result']} | "
            f"{escaped['Manual Pandas Result']} | {escaped['Match']} | {escaped['Accuracy Notes']} |"
        )

    report_content = "\n".join(
        [
            "# PandasAI vs Manual Pandas Comparison Report",
            "",
            f"*Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*",
            "",
            "## 1. Side-by-Side Comparison (Actual Computed Values)",
            "",
            *table_lines,
            "",
            "## 2. Why PandasAI Is Useful",
            "- Enables fast exploratory analysis using plain English without writing boilerplate `groupby`, `sort_values`, or filtering pipelines.",
            "- Lowers the barrier for non-technical stakeholders to ask ad-hoc questions about tabular data.",
            "- Speeds up initial hypothesis testing before building formal Python scripts.",
            "",
            "## 3. Why Manual Pandas Is Important",
            "- Provides 100% deterministic, reproducible, and auditable code.",
            "- Gives analysts explicit control over edge cases such as duplicate startups across rounds, case sensitivity, `NaN` exclusion, and unit formatting.",
            "- Executes locally without API latency, token costs, or external network dependencies.",
            "",
            "## 4. Accuracy Differences & Sources of Discrepancy",
            "- **Row Count vs Unique Entities:** Questions like *'How many startups are present?'* are ambiguous—an LLM may count DataFrame rows (funding deals) instead of distinct `startup_name` values.",
            "- **Single Record vs Aggregated Sum:** Asking *'Which startup received the highest funding?'* can yield either the largest single round or the highest cumulative sum across multiple rounds.",
            "- **Data Cleaning Sensitivity:** Raw columns like `City  Location` (double space), `InvestmentnType` (typo), and Indian comma-formatted USD strings cause errors unless thoroughly cleaned first.",
            "",
            "## 5. Limitations of Natural-Language Queries",
            "- Results can vary across prompts, LLM versions, and temperature settings.",
            "- Requires external API credentials, network connectivity, and rate-limit management.",
            "- Can silently misinterpret business definitions (e.g., mean vs median, gross vs per-round funding) without raising a Python exception.",
            "",
            "## 6. When a Data Analyst Should Verify AI-Generated Answers",
            "- Always verify before sharing numbers in executive reports, financial summaries, or stakeholder decisions.",
            "- Always cross-check aggregations (`sum`, `mean`, `nunique`) when the dataset contains missing values, duplicate entities, or inconsistent categories.",
            "- Treat PandasAI as an exploratory assistant and manual Pandas as the source of truth.",
            "",
        ]
    )
    report_path.write_text(report_content, encoding="utf-8")
    logger.info("Saved comparison report Markdown to '%s'.", report_path)
    return comp_df


def run_error_handling_verification(logger: logging.Logger) -> None:
    """Exercise error-handling branches safely and record them in logs/error_log.txt."""
    logger.info("Starting Task 3 error-handling verification suite.")

    # 1. Missing dataset file
    try:
        load_dataset(BASE_DIR / "data" / "nonexistent_dataset.csv", logger)
    except FileNotFoundError:
        logger.info("Verified: missing dataset file handled cleanly without crash.")

    # 2. Empty dataset
    try:
        clean_dataset(pd.DataFrame(), logger)
    except ValueError:
        logger.info("Verified: empty DataFrame handled cleanly without crash.")

    # 3. Missing/invalid API key initialization
    pai_obj, mode = initialize_pandasai(pd.DataFrame({"a": [1]}), "your_api_key_here", logger)
    logger.info("Verified: missing API key returned mode='%s' without raising.", mode)

    # 4. Simulated failing query followed by valid execution (must continue)
    class _FailingThenWorkingMock:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, question: str) -> str:
            self.calls += 1
            if self.calls == 1:
                raise ConnectionError("Simulated API network error with key sk-testsecret1234567890")
            if self.calls == 2:
                return ""  # Simulated empty LLM response
            return "Simulated recovery response"

    mock = _FailingThenWorkingMock()
    r1 = execute_pandasai_query(mock, "mock", 1, "Simulated connection failure query", logger)
    r2 = execute_pandasai_query(mock, "mock", 2, "Simulated empty response query", logger)
    r3 = execute_pandasai_query(mock, "mock", 3, "Simulated valid follow-up query", logger)
    r4 = execute_pandasai_query(mock, "mock", 4, "", logger)

    logger.info(
        "Verification query statuses -> Q1:%s, Q2:%s, Q3:%s, Q4:%s",
        r1["status"],
        r2["status"],
        r3["status"],
        r4["status"],
    )


def main() -> int:
    """Run the complete W5D1 PandasAI pipeline."""
    parser = argparse.ArgumentParser(description="W5D1 PandasAI - Indian Startup Funding Analysis")
    parser.add_argument(
        "--verify-error-handling",
        action="store_true",
        help="Run built-in error handling verification tests and log results.",
    )
    args = parser.parse_args()

    load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)
    openai_api_key = os.getenv("OPENAI_API_KEY")
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    gemini_model = os.getenv("GEMINI_MODEL", "gemini/gemini-3.5-flash-lite")
    secret_keys: list[str | None] = [openai_api_key, gemini_api_key]
    logger = configure_logging(ERROR_LOG_FILE, secret_keys=secret_keys)

    logger.info("Starting W5D1 PandasAI pipeline from root: %s", BASE_DIR)

    if args.verify_error_handling:
        run_error_handling_verification(logger)

    try:
        raw_df = load_dataset(DATA_FILE, logger)
        cleaned_df = clean_dataset(raw_df, logger)
        inspect_dataset(raw_df, cleaned_df, DATASET_SUMMARY_FILE, logger)

        pai_obj, backend_mode = initialize_pandasai(
            cleaned_df,
            openai_api_key,
            logger,
            gemini_api_key=gemini_api_key,
            gemini_model=gemini_model,
        )
        pandasai_results = run_all_queries(
            pai_obj=pai_obj,
            backend_mode=backend_mode,
            queries=NATURAL_LANGUAGE_QUERIES,
            txt_path=PANDASAI_TXT_FILE,
            csv_path=PANDASAI_CSV_FILE,
            logger=logger,
            api_key=secret_keys,
        )

        manual_results = run_manual_pandas_analysis(cleaned_df, logger)
        compare_results(
            pandasai_results=pandasai_results,
            manual_results=manual_results,
            csv_path=COMPARISON_CSV_FILE,
            report_path=COMPARISON_REPORT_FILE,
            logger=logger,
        )

        logger.info("Pipeline completed successfully.")
        return 0
    except (FileNotFoundError, ValueError, TypeError) as exc:
        logger.error("Pipeline stopped due to data/input error: %s", exc)
        print(f"\n[ERROR] {exc}")
        return 1
    except Exception as exc:
        logger.error("Unhandled pipeline exception: %s", exc, exc_info=True)
        print(f"\n[ERROR] Unexpected failure: {sanitize_sensitive_text(str(exc), secret_keys)}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
