"""Unit and E2E tests for W8D3 PPT Report Export using python-pptx."""

from __future__ import annotations

import io
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

W8D3_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W8D3_DIR.parent
if str(W8D3_DIR) not in sys.path:
    sys.path.insert(0, str(W8D3_DIR))

from app import create_app  # noqa: E402
from ppt_exporter import (  # noqa: E402
    PPTReportService,
    build_groq_summary_prompt,
    extract_5_ppt_insights,
    parse_csv_bytes,
    render_insight_chart_png,
)


def _stub_groq_caller(prompt: str) -> tuple[str, str]:
    assert "5 data insights" in prompt
    words = [
        "TradeSight's", "export", "analytics", "across", "1,250", "B2B", "shipments", "show",
        "strong", "top-line", "scale", "alongside", "clear", "operational", "improvement",
        "targets.", "Realized", "revenue", "totaled", "INR", "1,724,140,493.69,", "with",
        "the", "top", "five", "destination", "markets", "led", "by", "Japan", "driving",
        "a", "substantial", "share", "of", "earnings.", "Monthly", "billing", "peaked",
        "during", "high-volume", "dispatch", "windows,", "underscoring", "the", "need",
        "for", "proactive", "carrier", "and", "working", "capital", "planning.", "However,",
        "delivery", "performance", "remains", "a", "critical", "gap,", "with", "654",
        "of", "1,250", "orders", "(52.32%)", "arriving", "late", "and", "114", "shipments",
        "hitting", "customs", "holds.", "Compliance", "exceptions", "added", "substantial",
        "clearance", "delays", "across", "198", "flagged", "shipments,", "primarily",
        "driven", "by", "customs", "inspection", "holds", "and", "documentation", "issues.",
        "Foreign", "exchange", "settlement", "also", "reduced", "net", "margins", "by",
        "INR", "-1,230,050.67,", "concentrated", "at", "Chennai", "Port", "while",
        "Ennore", "Port", "delivered", "positive", "FX", "results.", "Leadership",
        "should", "enforce", "pre-dispatch", "compliance", "audits,", "apply", "FX",
        "hedging", "on", "Chennai", "Port", "receivables,", "and", "protect", "carrier",
        "capacity", "across", "priority", "corridors", "to", "improve", "on-time",
        "delivery", "and", "safeguard", "margins", "over", "the", "next", "quarter.",
    ]
    recs = (
        "\n\nRECOMMENDATIONS:\n"
        "1. Enforce pre-shipment document verification to cut customs holds.\n"
        "2. Hedge FX receivables routed through Chennai Port.\n"
        "3. Reserve dedicated carrier capacity for top 5 revenue markets."
    )
    return " ".join(words) + recs, "llama-3.3-70b-versatile"


def test_five_chart_insights_and_png_rendering() -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    df = parse_csv_bytes(csv_path.read_bytes(), csv_path.name)
    insights = extract_5_ppt_insights(df, csv_path.name)
    assert len(insights) == 5

    prompt = build_groq_summary_prompt(insights, csv_path.name)
    assert "200 words" in prompt

    png_bytes = render_insight_chart_png(insights[0])
    assert png_bytes.startswith(b"\x89PNG")


def test_full_e2e_ppt_export_contains_seven_slides_and_five_charts(tmp_path: Path) -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    service = PPTReportService(temp_dir=tmp_path, groq_caller=_stub_groq_caller)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    home = client.get("/")
    assert home.status_code == 200
    assert "/cia/export-ppt/" in home.text

    upload = client.post(
        "/cia/csv-upload",
        files={"file": ("da_b2b_orders.csv", csv_path.read_bytes(), "text/csv")},
    )
    assert upload.status_code == 200
    session_id = upload.json()["session_id"]

    summary = client.post("/cia/exec-summary", json={"session_id": session_id})
    assert summary.status_code == 200
    assert summary.json()["word_count"] >= 140

    ppt = client.get(f"/cia/export-ppt/{session_id}")
    assert ppt.status_code == 200
    assert "presentationml" in ppt.headers["content-type"]

    prs = Presentation(io.BytesIO(ppt.content))
    assert len(prs.slides) == 7

    # Slides 2..6 (indices 1..5) must each include an embedded PNG chart
    for slide_idx in range(1, 6):
        pictures = [
            s for s in prs.slides[slide_idx].shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE
        ]
        assert len(pictures) == 1

    # Every slide should have presenter speaker notes
    assert all(slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip() for slide in prs.slides)
