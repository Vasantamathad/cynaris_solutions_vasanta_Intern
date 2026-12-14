"""Unit and API tests for W7D1 CIA Data Analyst Mode (CSV Upload + PandasAI)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

W7D1_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W7D1_DIR.parent
if str(W7D1_DIR) not in sys.path:
    sys.path.insert(0, str(W7D1_DIR))

from analyst_engine import (  # noqa: E402
    CIAPandasAIAnalyst,
    CSVValidationError,
    EmptyQueryError,
    PandasAIQueryError,
    SessionNotFoundError,
    compute_manual_pandas_ground_truth,
)
from app import create_app  # noqa: E402
from error_logger import QueryErrorLogger  # noqa: E402


def _stub_query_runner(df: pd.DataFrame, question: str) -> tuple[Any, str]:
    """Deterministic local runner for offline unit tests."""
    q_lower = question.lower()
    if "force_fail" in q_lower:
        raise RuntimeError("Simulated LLM execution failure")
    if "unanswered_case" in q_lower:
        return "Unfortunately, I was not able to answer your question.", ""
    if "total realized" in q_lower:
        return round(float(df["order_value_inr_realized"].sum()), 2), "df['order_value_inr_realized'].sum()"
    return f"Rows={len(df)}", "len(df)"


def test_load_real_indian_csv_and_manual_ground_truth(tmp_path: Path) -> None:
    dataset_path = REPO_ROOT / "da_b2b_orders.csv"
    assert dataset_path.exists(), "Expected da_b2b_orders.csv in repository root"

    logger = QueryErrorLogger(tmp_path / "logs")
    analyst = CIAPandasAIAnalyst(error_logger=logger, query_runner=_stub_query_runner)
    session = analyst.register_csv_file(dataset_path)

    assert session.row_count == 1250
    assert session.column_count == 31
    assert "order_value_inr_realized" in session.columns
    assert "Chennai Port (INMAA)" in set(session.dataframe["origin_port"].unique())

    gt = compute_manual_pandas_ground_truth(session.dataframe)
    assert gt["q1_revenue_and_margin"]["expected"]["total_realized_revenue_inr"] > 0
    assert 0 < gt["q1_revenue_and_margin"]["expected"]["average_profit_margin_pct"] < 100
    assert len(gt["q2_top3_countries_gross_profit"]["expected"]) == 3
    assert gt["q3_compliance_exceptions_and_transit"]["expected"]["exception_count"] > 0


def test_csv_upload_validation_and_error_logging(tmp_path: Path) -> None:
    logger = QueryErrorLogger(tmp_path / "logs")
    analyst = CIAPandasAIAnalyst(error_logger=logger, query_runner=_stub_query_runner)

    with pytest.raises(CSVValidationError):
        analyst.register_csv_bytes(b"plain text", "notes.txt")

    with pytest.raises(CSVValidationError):
        analyst.register_csv_bytes(b"", "empty.csv")

    with pytest.raises(CSVValidationError):
        analyst.register_csv_bytes(b"col1,col2\n", "headers_only.csv")

    records = logger.read_error_records()
    assert len(records) == 3
    assert all(r["stage"] == "csv_upload" for r in records)
    assert logger.text_log_path.exists()


def test_failed_queries_are_caught_and_logged(tmp_path: Path) -> None:
    logger = QueryErrorLogger(tmp_path / "logs")
    analyst = CIAPandasAIAnalyst(error_logger=logger, query_runner=_stub_query_runner)
    session = analyst.register_csv_bytes(
        b"order_id,order_value_inr_realized\nORD-1,15000.5\n",
        "sample_india.csv",
    )

    with pytest.raises(EmptyQueryError):
        analyst.ask(session.session_id, "   ")

    with pytest.raises(SessionNotFoundError):
        analyst.ask("unknown-id", "What is total realized revenue?")

    with pytest.raises(PandasAIQueryError):
        analyst.ask(session.session_id, "trigger force_fail")

    with pytest.raises(PandasAIQueryError):
        analyst.ask(session.session_id, "trigger unanswered_case")

    records = logger.read_error_records()
    assert len(records) == 4
    assert [r["error_type"] for r in records] == [
        "EmptyQueryError",
        "SessionNotFoundError",
        "RuntimeError",
        "PandasAIQueryError",
    ]


def test_fastapi_csv_upload_and_query_endpoints(tmp_path: Path) -> None:
    logger = QueryErrorLogger(tmp_path / "logs")
    analyst = CIAPandasAIAnalyst(error_logger=logger, query_runner=_stub_query_runner)
    client = TestClient(create_app(analyst))

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    csv_bytes = (REPO_ROOT / "da_b2b_orders.csv").read_bytes()
    upload_resp = client.post(
        "/cia/csv-upload",
        files={"file": ("da_b2b_orders.csv", csv_bytes, "text/csv")},
    )
    assert upload_resp.status_code == 200
    upload_data = upload_resp.json()
    session_id = upload_data["session_id"]
    assert upload_data["row_count"] == 1250

    query_resp = client.post(
        "/cia/pandasai-query",
        json={"session_id": session_id, "question": "What is the total realized revenue?"},
    )
    assert query_resp.status_code == 200
    assert query_resp.json()["answer"] > 0

    bad_query = client.post(
        "/cia/pandasai-query",
        json={"session_id": session_id, "question": "trigger force_fail"},
    )
    assert bad_query.status_code == 502

    errors_resp = client.get("/cia/errors")
    assert errors_resp.status_code == 200
    assert errors_resp.json()["count"] == 1
