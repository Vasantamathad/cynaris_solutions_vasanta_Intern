"""Focused W8D2 tests for recommendations and PPT rendering."""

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
from eda_and_groq import ExecSummaryService  # noqa: E402


def _stub_groq_caller(prompt: str) -> tuple[str, str]:
    assert "Given these 5 data insights:" in prompt
    assert "approximately 200 words" in prompt
    assert "RECOMMENDATIONS:" in prompt
    return (
        "The data shows a profitable B2B operation with meaningful execution risks. "
        "Leadership should focus on delay reduction, customs controls, and currency "
        "protection to preserve margins.\n\n"
        "RECOMMENDATIONS:\n"
        "1. Add pre-shipment compliance checks.\n"
        "2. Hedge currency exposure on high-loss lanes.\n"
        "3. Prioritize capacity for top-margin corridors.",
        "test-model",
    )


def test_w8d2_recommendations_are_generated_and_rendered_on_ppt(tmp_path: Path) -> None:
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    service = ExecSummaryService(temp_dir=tmp_path, groq_caller=_stub_groq_caller)
    client = TestClient(create_app(service=service, preload_default_csv=False))

    upload = client.post(
        "/cia/csv-upload",
        files={"file": ("da_b2b_orders.csv", csv_path.read_bytes(), "text/csv")},
    )
    assert upload.status_code == 200
    session_id = upload.json()["session_id"]

    summary = client.post("/cia/exec-summary", json={"session_id": session_id})
    assert summary.status_code == 200
    assert summary.json()["recommendations"] == [
        "Add pre-shipment compliance checks.",
        "Hedge currency exposure on high-loss lanes.",
        "Prioritize capacity for top-margin corridors.",
    ]

    ppt = client.get(f"/cia/export-ppt/{session_id}")
    assert ppt.status_code == 200
    prs = Presentation(io.BytesIO(ppt.content))
    assert len(prs.slides) == 7
    recommendation_slide_text = " ".join(
        shape.text for shape in prs.slides[-1].shapes if hasattr(shape, "text")
    )
    assert "Recommended Actions" in recommendation_slide_text
    assert "Add pre-shipment compliance checks." in recommendation_slide_text
