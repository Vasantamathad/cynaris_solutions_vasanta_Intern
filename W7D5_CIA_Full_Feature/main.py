"""W7D5 live E2E verification: CSV upload -> 5 PandasAI queries -> answer + Plotly JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from analyst_engine import DEFAULT_CSV_PATH  # noqa: E402
from app import create_app  # noqa: E402

FIVE_QUERIES: list[str] = [
    "Which are the top 5 destination countries by total gross_profit_inr?",
    "What is the total fx_gain_loss_inr by origin_port?",
    "How many orders are in each shipment_status category?",
    "What is the average shipping_cost_inr by shipping_mode?",
    "Show monthly total order_value_inr_realized trend.",
]


def main() -> int:
    if not DEFAULT_CSV_PATH.exists():
        raise FileNotFoundError(f"Expected dataset not found: {DEFAULT_CSV_PATH}")

    client = TestClient(create_app(preload_default_csv=False))

    # 1. Upload CSV via POST /cia/csv-upload
    upload_resp = client.post(
        "/cia/csv-upload",
        files={"file": (DEFAULT_CSV_PATH.name, DEFAULT_CSV_PATH.read_bytes(), "text/csv")},
    )
    if upload_resp.status_code != 200:
        raise RuntimeError(f"CSV upload failed ({upload_resp.status_code}): {upload_resp.text}")

    upload_info = upload_resp.json()
    session_id = upload_info["session_id"]
    print(
        f"Uploaded {upload_info['filename']} -> session={session_id}, "
        f"rows={upload_info['row_count']}, temp_file={upload_info['temp_csv_path']}"
    )

    # 2. Test 5 queries via POST /cia/analyze
    results: list[dict[str, Any]] = []
    succeeded = 0
    for idx, question in enumerate(FIVE_QUERIES, start=1):
        print(f"\n[Q{idx}/5] {question}")
        resp = client.post(
            "/cia/analyze",
            json={"session_id": session_id, "question": question},
        )
        if resp.status_code != 200:
            print(f"  -> FAILED ({resp.status_code}): {resp.text}")
            results.append({"index": idx, "question": question, "status": "failed", "error": resp.text})
            continue

        body = resp.json()
        succeeded += 1
        trace = (body["plotly_json"].get("data") or [{}])[0]
        labels = trace.get("labels") or trace.get("x") or []
        values = trace.get("values") or trace.get("y") or []
        print(f"  -> Answer ({body['latency_ms']} ms): {body['answer']}")
        print(f"  -> Plotly JSON ready for Chart.js: hint={body['plotly_json'].get('chart_hint')}, points={len(labels)}")
        results.append(
            {
                "index": idx,
                "question": question,
                "status": "success",
                "answer": body["answer"],
                "chart_hint": body["plotly_json"].get("chart_hint"),
                "chart_points": len(labels),
                "labels_preview": labels[:5],
                "values_preview": values[:5],
                "plotly_json": body["plotly_json"],
                "latency_ms": body["latency_ms"],
            }
        )

    reports_dir = PACKAGE_DIR / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "w7d5_5_queries_results.json"
    json_path.write_text(
        json.dumps(
            {
                "dataset": upload_info["filename"],
                "session_id": session_id,
                "queries_succeeded": succeeded,
                "queries_total": len(FIVE_QUERIES),
                "results": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    md_lines = [
        "# W7D5: CIA Data Analyst Mode - 5-Query Full Feature Verification",
        "",
        f"- Dataset: `{upload_info['filename']}` ({upload_info['row_count']} rows)",
        f"- Session Temp File: `{upload_info['temp_csv_path']}`",
        f"- Queries Succeeded: {succeeded}/5",
        "",
        "| # | Question | Status | Chart.js Type | Chart Points | Latency (ms) |",
        "|---|---|---|---|---:|---:|",
    ]
    for item in results:
        md_lines.append(
            f"| Q{item['index']} | {item['question']} | {item['status']} | "
            f"{item.get('chart_hint', '-')} | {item.get('chart_points', 0)} | {item.get('latency_ms', '-')} |"
        )
    md_path = reports_dir / "w7d5_verification_report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print("\n" + "=" * 64)
    print(f"5-Query E2E completed: {succeeded}/5 succeeded")
    print(f"Saved report: {md_path}")
    print(f"Saved JSON:   {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
