"""W8D3 live E2E verification: upload CSV -> 5 visual EDA insights -> AI summary -> 7-slide PPTX."""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from app import create_app  # noqa: E402
from ppt_exporter import DEFAULT_CSV_PATH  # noqa: E402


def main() -> int:
    load_dotenv(PACKAGE_DIR / ".env")
    csv_path = Path(os.getenv("W8D3_DATASET_PATH", str(DEFAULT_CSV_PATH)))
    if not csv_path.is_absolute():
        csv_path = (PACKAGE_DIR / csv_path).resolve()

    client = TestClient(create_app(preload_default_csv=False))

    # 1. Upload CSV -> 5 chart-backed EDA insights
    upload_resp = client.post(
        "/cia/csv-upload",
        files={"file": (csv_path.name, csv_path.read_bytes(), "text/csv")},
    )
    if upload_resp.status_code != 200:
        raise RuntimeError(f"Upload failed: {upload_resp.text}")
    upload_data = upload_resp.json()
    session_id = upload_data["session_id"]
    print(f"[1/3] Uploaded {upload_data['filename']} ({upload_data['row_count']} rows) -> {len(upload_data['insights'])} visual insights")

    # 2. Generate ~200-word AI summary
    summary_resp = client.post("/cia/exec-summary", json={"session_id": session_id})
    if summary_resp.status_code != 200:
        raise RuntimeError(f"Summary failed ({summary_resp.status_code}): {summary_resp.text}")
    summary_data = summary_resp.json()
    print(f"[2/3] Summary ({summary_data['model']}): {summary_data['word_count']} words")
    print(f"\n{summary_data['executive_summary']}\n")

    # 3. Export 7-slide PPTX and inspect embedded charts + speaker notes
    ppt_resp = client.get(f"/cia/export-ppt/{session_id}")
    if ppt_resp.status_code != 200:
        raise RuntimeError(f"PPT export failed: {ppt_resp.text}")

    prs = Presentation(io.BytesIO(ppt_resp.content))
    slide_count = len(prs.slides)
    embedded_charts = sum(
        1
        for slide in prs.slides
        for shape in slide.shapes
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE
    )
    notes_count = sum(1 for slide in prs.slides if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip())
    print(
        f"[3/3] Exported PPTX ({len(ppt_resp.content)} bytes, {slide_count} slides, "
        f"{embedded_charts} embedded charts, {notes_count} slides with speaker notes)"
    )

    reports_dir = PACKAGE_DIR / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    ppt_out = reports_dir / "tradesight_ppt_report.pptx"
    ppt_out.write_bytes(ppt_resp.content)

    md_lines = [
        "# W8D3: PPT Report Export Verification",
        "",
        f"- Dataset: `{upload_data['filename']}` ({upload_data['row_count']} rows x {upload_data['column_count']} cols)",
        f"- Model: `{summary_data['model']}`",
        f"- Summary Word Count: {summary_data['word_count']} words",
        f"- Exported PPTX: `reports/{ppt_out.name}` ({slide_count} slides, {embedded_charts} embedded matplotlib charts, {notes_count} speaker-note slides)",
        "",
        "## Slide Map",
        "",
        "- Slide 1: Title Slide (Report title, dataset metadata, model & date)",
    ]
    for item in upload_data["insights"]:
        md_lines.append(
            f"- Slide {item['index'] + 1}: {item['title']} - `{item['headline_metric']}` (embedded `{item['chart_kind']}` chart)"
        )
    md_lines.append("- Slide 7: AI Executive Summary & Strategic Recommendations")
    md_lines.extend(["", "## Executive Summary", "", summary_data["executive_summary"], "", "## Recommendations", ""])
    for idx, rec in enumerate(summary_data["recommendations"], start=1):
        md_lines.append(f"{idx}. {rec}")

    md_out = reports_dir / "ppt_export_verification.md"
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    json_out = reports_dir / "w8d3_e2e_results.json"
    json_out.write_text(
        json.dumps(
            {
                "dataset": upload_data["filename"],
                "session_id": session_id,
                "insights": upload_data["insights"],
                "model": summary_data["model"],
                "word_count": summary_data["word_count"],
                "executive_summary": summary_data["executive_summary"],
                "recommendations": summary_data["recommendations"],
                "ppt_file": str(ppt_out.name),
                "ppt_slide_count": slide_count,
                "embedded_charts_count": embedded_charts,
                "speaker_notes_slides": notes_count,
                "ppt_bytes": len(ppt_resp.content),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Saved report: {md_out}")
    print(f"Saved PPTX:   {ppt_out}")
    print(f"Saved JSON:   {json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
