"""Unit and E2E tests for W8D2 Business Recommendations AI Narrative & PPTX Export."""

from __future__ import annotations

import io
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation

W8D2_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W8D2_DIR.parent
if str(W8D2_DIR) not in sys.path:
    sys.path.insert(0, str(W8D2_DIR))

from app import create_app  # noqa: E402
from narrative_engine import (  # noqa: E402
    BusinessRecommendationsService,
    build_recommendation_prompt,
    extract_business_insights,
    parse_csv_bytes,
)


def _stub_groq_caller(prompt: str) -> tuple[str, str]:
    assert "5 verified analytics insights" in prompt
    words = [
        "TradeSight's", "export", "analytics", "highlight", "three", "immediate", "margin",
        "and", "reliability", "levers", "across", "1,250", "B2B", "shipments.", "First,",
        "delivery", "slippage", "affects", "768", "orders", "(61.44%", "delayed", "or",
        "held),", "with", "Sea", "Freight", "handling", "1,031", "orders", "at", "INR",
        "74,703.51", "average", "cost", "while", "Air", "Cargo", "handles", "219", "orders",
        "at", "INR", "99,146.47.", "Second,", "compliance", "exceptions", "across", "198",
        "shipments", "add", "an", "average", "of", "8.28", "delay", "days,", "indicating",
        "that", "pre-shipment", "documentation", "audits", "can", "recover", "lost", "SLA",
        "adherence", "without", "shifting", "all", "volume", "to", "expensive", "air",
        "freight.", "Third,", "total", "cost", "structure", "shows", "freight", "and",
        "customs", "account", "for", "8.23%", "of", "spend,", "offering", "faster", "near-term",
        "savings", "than", "manufacturing", "COGS.", "Fourth,", "foreign", "exchange",
        "leakage", "is", "concentrated", "in", "EUR", "settlements", "and", "Chennai", "Port",
        "(INMAA),", "which", "lost", "INR", "-1,331,604.43", "compared", "with", "positive",
        "net", "FX", "at", "Ennore", "Port.", "Finally,", "Japan,", "Singapore,", "and",
        "Netherlands", "anchor", "top", "realized", "revenue", "corridors,", "led", "by",
        "flagship", "SKU", "PRD-105.", "Leadership", "should", "pair", "pre-dispatch",
        "customs", "checks", "with", "targeted", "EUR", "FX", "hedging", "and", "protected",
        "carrier", "allocations", "on", "priority", "corridors", "to", "defend", "the",
        "30.39%", "average", "margin", "while", "improving", "on-time", "delivery", "over",
        "next", "quarter.",
    ]
    narrative = " ".join(words)
    recs = (
        "\n\nRECOMMENDATIONS:\n"
        "P1 - High | Logistics & Compliance | Cut customs delays by 50% | Mandate pre-shipment customs verification before dispatch.\n"
        "P1 - High | Finance & Treasury | Reduce EUR & Chennai FX loss | Hedge EUR receivables and shorten settlement cycles.\n"
        "P2 - Medium | Account Management | Protect top 3 corridor SLAs | Reserve dedicated carrier slots for Japan, Singapore, and Netherlands."
    )
    return narrative + recs, "llama-3.3-70b-versatile"


def test_extract_five_insights_and_build_prompt() -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    df = parse_csv_bytes(csv_path.read_bytes(), csv_path.name)
    insights = extract_business_insights(df, csv_path.name)
    assert len(insights) == 5

    prompt = build_recommendation_prompt(insights, csv_path.name)
    assert "200 words" in prompt
    assert "PRIORITY | OWNER | TARGET KPI | ACTION" in prompt
    for item in insights:
        assert item.title in prompt


def test_full_e2e_upload_eda_recommendations_and_seven_slide_ppt(tmp_path: Path) -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    service = BusinessRecommendationsService(temp_dir=tmp_path, groq_caller=_stub_groq_caller)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    home = client.get("/")
    assert home.status_code == 200
    assert "/cia/csv-upload" in home.text
    assert "/cia/recommendations" in home.text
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

    rec = client.post("/cia/recommendations", json={"session_id": session_id})
    assert rec.status_code == 200
    rec_data = rec.json()
    assert 140 <= rec_data["word_count"] <= 230
    assert len(rec_data["recommendations"]) == 3
    assert rec_data["recommendations"][0]["owner"] == "Logistics & Compliance"

    ppt = client.get(f"/cia/export-ppt/{session_id}")
    assert ppt.status_code == 200
    assert "presentationml" in ppt.headers["content-type"]

    prs = Presentation(io.BytesIO(ppt.content))
    assert len(prs.slides) == 7
    slide7_tables = [shape for shape in prs.slides[6].shapes if shape.has_table]
    assert len(slide7_tables) == 1
