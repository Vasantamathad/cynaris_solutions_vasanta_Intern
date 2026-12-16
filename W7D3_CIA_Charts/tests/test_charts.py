"""Tests for W7D3 CIA Chart Generation (Plotly + Apache ECharts)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

W7D3_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W7D3_DIR.parent
if str(W7D3_DIR) not in sys.path:
    sys.path.insert(0, str(W7D3_DIR))

from app import create_app  # noqa: E402
from chart_engine import (  # noqa: E402
    CHART_BUILDERS,
    ChartInputError,
    detect_chart_intent,
    generate_chart_bundle,
    load_csv_file,
)


def test_detect_chart_intent_from_natural_language() -> None:
    assert detect_chart_intent("Show top destination countries by gross profit") == "country_profit"
    assert detect_chart_intent("Compare FX gain/loss across Indian ports") == "port_fx"
    assert detect_chart_intent("Show shipment status delivery delays") == "shipment_status"
    assert detect_chart_intent("Compare Sea Freight vs Air Cargo shipping cost") == "shipping_mode"
    assert detect_chart_intent("Plot monthly realized revenue trend") == "monthly_revenue"

    with pytest.raises(ChartInputError):
        detect_chart_intent("   ")


def test_generate_plotly_and_echarts_specs_for_all_presets() -> None:
    df = load_csv_file(REPO_ROOT / "da_b2b_orders.csv")
    assert len(df) == 1250

    for key in CHART_BUILDERS:
        bundle = generate_chart_bundle(df, chart_type=key)
        assert bundle["intent"] == key
        assert bundle["rows_used"] > 0
        assert "data" in bundle["plotly_spec"]
        assert "layout" in bundle["plotly_spec"]
        assert "series" in bundle["echarts_option"]
        assert len(bundle["echarts_option"]["series"]) >= 1


def test_fastapi_frontend_and_chart_endpoints() -> None:
    client = TestClient(create_app(REPO_ROOT / "da_b2b_orders.csv"))

    home = client.get("/")
    assert home.status_code == 200
    assert "plotly" in home.text.lower()
    assert "echarts" in home.text.lower()

    health = client.get("/health")
    assert health.status_code == 200
    assert "default" in health.json()["sessions"]

    resp = client.post(
        "/cia/generate-chart",
        json={"session_id": "default", "prompt": "Compare FX gain loss by Indian origin port"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "port_fx"
    assert body["rows_used"] == 3
    assert "plotly_spec" in body and "echarts_option" in body

    bad_resp = client.post(
        "/cia/generate-chart",
        json={"session_id": "default", "prompt": ""},
    )
    assert bad_resp.status_code == 400


def test_csv_upload_and_custom_chart_generation() -> None:
    client = TestClient(create_app(REPO_ROOT / "da_b2b_orders.csv"))
    csv_bytes = (REPO_ROOT / "da_b2b_orders.csv").read_bytes()

    upload = client.post(
        "/cia/upload-csv",
        files={"file": ("orders_copy.csv", csv_bytes, "text/csv")},
    )
    assert upload.status_code == 200
    session_id = upload.json()["session_id"]

    chart = client.post(
        "/cia/generate-chart",
        json={"session_id": session_id, "chart_type": "monthly_revenue"},
    )
    assert chart.status_code == 200
    assert chart.json()["intent"] == "monthly_revenue"
