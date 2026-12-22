"""W8D2 live E2E verification: upload CSV -> 5 insights -> AI narrative + recommendations -> 7-slide PPTX."""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from fastapi.testclient import TestClient
from pptx import Presentation

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from app import create_app  # noqa: E402
from narrative_engine import DEFAULT_CSV_PATH  # noqa: E402


def main() -> int:
    load_dotenv(PACKAGE_DIR / ".env")
    csv_path = Path(os.getenv("W8D2_DATASET_PATH", str(DEFAULT_CSV_PATH)))
    if not csv_path.is_absolute():
        csv_path = (PACKAGE_DIR / csv_path).resolve()

    client = TestClient(create_app(preload_default_csv=False))

    # 1. Upload CSV -> extract 5 analytics insights
    upload_resp = client.post(
        "/cia/csv-upload",
        files={"file": (csv_path.name, csv_path.read_bytes(), "text/csv")},
    )
    if upload_resp.status_code != 200:
        raise RuntimeError(f"Upload failed: {upload_resp.text}")
    upload_data = upload_resp.json()
    session_id = upload_data["session_id"]
    print(f"[1/3] Uploaded {upload_data['filename']} ({upload_data['row_count']} rows) -> {len(upload_data['insights'])} insights")

    # 2. Generate ~200-word AI narrative & business recommendations
    rec_resp = client.post("/cia/recommendations", json={"session_id": session_id})
    if rec_resp.status_code != 200:
        raise RuntimeError(f"Narrative generation failed ({rec_resp.status_code}): {rec_resp.text}")
    rec_data = rec_resp.json()
    print(f"[2/3] Generated narrative ({rec_data['model']}): {rec_data['word_count']} words")
    print(f"\n{rec_data['narrative']}\n")

    # 3. Export and verify 7-slide PPTX
    ppt_resp = client.get(f"/cia/export-ppt/{session_id}")
    if ppt_resp.status_code != 200:
        raise RuntimeError(f"PPT export failed: {ppt_resp.text}")

    prs = Presentation(io.BytesIO(ppt_resp.content))
    slide_count = len(prs.slides)
    print(f"[3/3] Exported PPTX ({len(ppt_resp.content)} bytes, {slide_count} slides)")

    reports_dir = PACKAGE_DIR / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    ppt_out = reports_dir / "tradesight_business_recommendations.pptx"
    ppt_out.write_bytes(ppt_resp.content)

    md_lines = [
        "# W8D2: Business Recommendations - AI Narrative from Analytics",
        "",
        f"- Dataset: `{upload_data['filename']}` ({upload_data['row_count']} rows x {upload_data['column_count']} cols)",
        f"- Model: `{rec_data['model']}`",
        f"- Narrative Word Count: {rec_data['word_count']} words",
        f"- Exported PowerPoint: `reports/{ppt_out.name}` ({slide_count} slides: 1 title + 5 insights + 1 recommendations)",
        "",
        "## AI Executive Narrative",
        "",
        rec_data["narrative"],
        "",
        "## Prioritized Business Recommendations",
        "",
        "| Priority | Owner | Target KPI | Action |",
        "|---|---|---|---|",
    ]
    for rec in rec_data["recommendations"]:
        md_lines.append(
            f"| {rec['priority']} | {rec['owner']} | {rec['target_kpi']} | {rec['action']} |"
        )

    md_out = reports_dir / "business_recommendations.md"
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    json_out = reports_dir / "w8d2_e2e_results.json"
    json_out.write_text(
        json.dumps(
            {
                "dataset": upload_data["filename"],
                "session_id": session_id,
                "insights_count": len(upload_data["insights"]),
                "insights": upload_data["insights"],
                "model": rec_data["model"],
                "word_count": rec_data["word_count"],
                "narrative": rec_data["narrative"],
                "recommendations": rec_data["recommendations"],
                "ppt_file": str(ppt_out.name),
                "ppt_slide_count": slide_count,
                "ppt_bytes": len(ppt_resp.content),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Saved markdown: {md_out}")
    print(f"Saved PPTX:     {ppt_out}")
    print(f"Saved JSON:     {json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
