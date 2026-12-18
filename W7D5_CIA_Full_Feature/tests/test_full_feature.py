"""Unit and E2E API tests for W7D5 CIA Data Analyst Mode Full Feature."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi.testclient import TestClient

W7D5_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W7D5_DIR.parent
if str(W7D5_DIR) not in sys.path:
    sys.path.insert(0, str(W7D5_DIR))

from analyst_engine import CIADataAnalystService  # noqa: E402
from app import create_app  # noqa: E402


def _stub_pandasai_runner(df: pd.DataFrame, question: str) -> tuple[Any, str]:
    """Deterministic runner returning realistic DataFrames/strings for offline tests."""
    q = question.lower()
    if "country" in q or "countries" in q:
        out = (
            df.groupby("destination_country", as_index=False)["gross_profit_inr"]
            .sum()
            .sort_values("gross_profit_inr", ascending=False)
            .head(5)
        )
        return out, "df.groupby('destination_country')['gross_profit_inr'].sum().head(5)"
    if "fx" in q or "origin_port" in q:
        out = df.groupby("origin_port", as_index=False)["fx_gain_loss_inr"].sum()
        return out, "df.groupby('origin_port')['fx_gain_loss_inr'].sum()"
    if "shipment_status" in q:
        out = df["shipment_status"].value_counts().reset_index()
        out.columns = ["shipment_status", "order_count"]
        return out, "df['shipment_status'].value_counts()"
    if "shipping_mode" in q:
        out = df.groupby("shipping_mode", as_index=False)["shipping_cost_inr"].mean()
        return out, "df.groupby('shipping_mode')['shipping_cost_inr'].mean()"
    return f"Processed {len(df)} rows", "len(df)"


def test_frontend_serves_chartjs_and_upload_ui(tmp_path: Path) -> None:
    service = CIADataAnalystService(temp_dir=tmp_path, query_runner=_stub_pandasai_runner)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    home = client.get("/")
    assert home.status_code == 200
    assert "chart.js" in home.text.lower()
    assert "/cia/csv-upload" in home.text
    assert "/cia/analyze" in home.text


def test_csv_upload_and_five_queries_return_answer_and_plotly_json(tmp_path: Path) -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    assert csv_path.exists()

    service = CIADataAnalystService(temp_dir=tmp_path, query_runner=_stub_pandasai_runner)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    upload_resp = client.post(
        "/cia/csv-upload",
        files={"file": ("da_b2b_orders.csv", csv_path.read_bytes(), "text/csv")},
    )
    assert upload_resp.status_code == 200
    upload_data = upload_resp.json()
    session_id = upload_data["session_id"]
    assert upload_data["row_count"] == 1250
    assert (tmp_path / upload_data["temp_csv_path"]).exists()

    five_queries = [
        "Which are the top 5 destination countries by total gross_profit_inr?",
        "What is the total fx_gain_loss_inr by origin_port?",
        "How many orders are in each shipment_status category?",
        "What is the average shipping_cost_inr by shipping_mode?",
        "Show monthly total order_value_inr_realized trend.",
    ]

    for question in five_queries:
        resp = client.post(
            "/cia/analyze",
            json={"session_id": session_id, "question": question},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["answer"]
        plotly_json = body["plotly_json"]
        assert "data" in plotly_json and len(plotly_json["data"]) >= 1
        assert "layout" in plotly_json
        trace = plotly_json["data"][0]
        labels = trace.get("labels") or trace.get("x")
        values = trace.get("values") or trace.get("y")
        assert isinstance(labels, list) and len(labels) > 0
        assert isinstance(values, list) and len(values) == len(labels)


def test_error_handling_for_invalid_csv_and_bad_queries(tmp_path: Path) -> None:
    service = CIADataAnalystService(temp_dir=tmp_path, query_runner=_stub_pandasai_runner)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    bad_file = client.post(
        "/cia/csv-upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_file.status_code == 400

    missing_session = client.post(
        "/cia/analyze",
        json={"session_id": "missing", "question": "Show top countries"},
    )
    assert missing_session.status_code == 404

    empty_question = client.post(
        "/cia/analyze",
        json={"session_id": "missing", "question": "   "},
    )
    assert empty_question.status_code == 400
