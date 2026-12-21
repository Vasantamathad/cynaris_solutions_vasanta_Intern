"""Unit and E2E tests for W8D1 Groq Executive Summary + 7-slide PPTX export."""

from __future__ import annotations

import io
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation

W8D1_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W8D1_DIR.parent
if str(W8D1_DIR) not in sys.path:
    sys.path.insert(0, str(W8D1_DIR))

from app import create_app  # noqa: E402
from eda_and_groq import (  # noqa: E402
    ExecSummaryService,
    build_groq_prompt,
    extract_5_eda_insights,
    parse_csv_bytes,
)


def _stub_groq_caller(prompt: str) -> tuple[str, str]:
    """Deterministic ~200-word response for offline automated testing."""
    assert "5 data insights" in prompt
    words = [
        "TradeSight's", "export", "operations", "delivered", "INR", "1,724,140,493.69",
        "in", "realized", "revenue", "across", "1,250", "B2B", "shipments", "with", "an",
        "average", "profit", "margin", "of", "30.39", "percent.", "Despite", "healthy",
        "gross", "margins,", "operational", "execution", "shows", "significant", "delivery",
        "slippage,", "with", "654", "orders", "(52.32%)", "arriving", "late", "against",
        "416", "on-time", "shipments.", "Compliance", "friction", "is", "a", "primary",
        "driver:", "198", "orders", "(15.84%)", "triggered", "exceptions,", "raising",
        "average", "transit", "duration", "to", "30.05", "days", "compared", "to", "22.5",
        "days", "overall.", "Foreign", "exchange", "settlement", "also", "eroded",
        "margins,", "resulting", "in", "a", "net", "FX", "loss", "of", "INR",
        "-1,230,050.67,", "concentrated", "heavily", "at", "Chennai", "Port", "(INMAA)",
        "at", "INR", "-1,331,604.43,", "while", "Ennore", "Port", "(INENR)", "achieved",
        "a", "net", "gain", "of", "INR", "265,851.55.", "Profit", "concentration",
        "remains", "strong", "in", "Japan,", "Singapore,", "and", "the", "Netherlands,",
        "which", "together", "anchor", "top", "corridor", "earnings.", "Addressing",
        "customs", "clearance", "bottlenecks,", "enforcing", "pre-dispatch", "checks,",
        "and", "expanding", "FX", "hedging", "at", "high-volume", "southern", "ports",
        "will", "protect", "realized", "margins", "and", "improve", "on-time",
        "reliability", "over", "the", "next", "quarter.", "Operations", "and",
        "finance", "leaders", "should", "prioritize", "SLA", "recovery", "across",
        "key", "sea", "and", "air", "lanes", "to", "sustain", "profitable",
        "international", "growth", "while", "reducing", "avoidable", "penalties",
        "and", "working", "capital", "delays", "across", "priority", "enterprise",
        "buyer", "accounts", "immediately.",
    ]
    summary = " ".join(words)
    recs = (
        "\n\nRECOMMENDATIONS:\n"
        "1. Add pre-shipment compliance checks to cut customs holds.\n"
        "2. Hedge FX exposure for EUR and Chennai Port shipments.\n"
        "3. Prioritize carrier capacity on Japan, Singapore, and Netherlands lanes."
    )
    return summary + recs, "llama-3.3-70b-versatile"


def test_eda_extracts_five_insights_and_builds_groq_prompt() -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    df = parse_csv_bytes(csv_path.read_bytes(), csv_path.name)
    insights = extract_5_eda_insights(df, csv_path.name)
    assert len(insights) == 5

    prompt = build_groq_prompt(insights, csv_path.name)
    assert "200 words" in prompt
    assert "RECOMMENDATIONS:" in prompt
    for item in insights:
        assert item.title in prompt


def test_full_e2e_upload_eda_summary_and_seven_slide_ppt(tmp_path: Path) -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    service = ExecSummaryService(temp_dir=tmp_path, groq_caller=_stub_groq_caller)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    home = client.get("/")
    assert home.status_code == 200
    assert "/cia/csv-upload" in home.text
    assert "/cia/exec-summary" in home.text
    assert "/cia/export-ppt/" in home.text

    upload = client.post(
        "/cia/csv-upload",
        files={"file": ("da_b2b_orders.csv", csv_path.read_bytes(), "text/csv")},
    )
    assert upload.status_code == 200
    up_data = upload.json()
    session_id = up_data["session_id"]
    assert up_data["row_count"] == 1250
    assert len(up_data["insights"]) == 5

    summary = client.post("/cia/exec-summary", json={"session_id": session_id})
    assert summary.status_code == 200
    sum_data = summary.json()
    assert 150 <= sum_data["word_count"] <= 230
    assert len(sum_data["recommendations"]) == 3

    ppt = client.get(f"/cia/export-ppt/{session_id}")
    assert ppt.status_code == 200
    assert "presentationml" in ppt.headers["content-type"]

    prs = Presentation(io.BytesIO(ppt.content))
    assert len(prs.slides) == 7  # 1 title + 5 insight slides + 1 recommendation slide
