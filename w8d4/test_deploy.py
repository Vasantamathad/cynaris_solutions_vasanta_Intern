import io
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from pptx import Presentation

# Ensure w8d4 can be imported whether pytest runs from repo root or inside w8d4/.
W8D4_DIR = Path(__file__).resolve().parent
if str(W8D4_DIR) not in sys.path:
    sys.path.insert(0, str(W8D4_DIR))

from app import app  # noqa: E402

client = TestClient(app)


def test_health_and_api_docs():
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["version"] == "1.0.0"
    assert isinstance(body["active_sessions"], int)

    docs = client.get("/docs")
    assert docs.status_code == 200

    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json().get("paths", {})
    assert "/api/upload-csv" in paths
    assert "/api/query" in paths
    assert "/api/summary" in paths
    assert "/api/export-ppt/{session_id}" in paths


def test_frontend_loads():
    res = client.get("/")
    assert res.status_code == 200
    html = res.text.lower()
    assert "chart.js" in html
    assert "/docs" in html
    assert "/api/upload-csv" in html


def test_upload_validation_never_500():
    bad_ext = client.post(
        "/api/upload-csv",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad_ext.status_code == 400

    empty_csv = client.post(
        "/api/upload-csv",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty_csv.status_code == 400

    bad_csv = client.post(
        "/api/upload-csv",
        files={"file": ("broken.csv", b"col1,col2\n", "text/csv")},
    )
    assert bad_csv.status_code < 500


def test_full_end_to_end_pipeline():
    # 1. Load bundled sample CSV
    sample = client.post("/api/load-sample")
    assert sample.status_code == 200
    sample_data = sample.json()
    sid = sample_data["session_id"]
    assert sample_data["rows"] > 0
    assert sample_data["cols"] > 0
    assert isinstance(sample_data["insights"], list)

    # 2. Upload custom CSV
    csv_bytes = (
        b"order_id,destination_country,origin_port,shipping_mode,order_value_inr_realized,gross_profit_inr,profit_margin_pct\n"
        b"ORD-1,UAE,Chennai Port (INMAA),Sea Freight,500000,120000,24.0\n"
        b"ORD-2,Germany,Ennore Port (INENR),Air Cargo,750000,180000,24.0\n"
        b"ORD-3,USA,Chennai Port (INMAA),Sea Freight,900000,210000,23.3\n"
    )
    upload = client.post(
        "/api/upload-csv",
        files={"file": ("smoke.csv", csv_bytes, "text/csv")},
    )
    assert upload.status_code == 200
    up_data = upload.json()
    sid = up_data["session_id"]
    assert up_data["rows"] == 3
    assert up_data["cols"] == 7

    # 3. Query endpoint + missing session guard
    missing = client.post(
        "/api/query",
        json={"session_id": "missing-id", "question": "Top countries by profit"},
    )
    assert missing.status_code == 404

    q_res = client.post(
        "/api/query",
        json={"session_id": sid, "question": "Which country has highest gross profit?"},
    )
    assert q_res.status_code == 200
    q_data = q_res.json()
    assert q_data["session_id"] == sid
    assert len(q_data["labels"]) > 0
    assert len(q_data["values"]) == len(q_data["labels"])

    # 4. Executive summary endpoint
    sum_res = client.post("/api/summary", json={"session_id": sid})
    assert sum_res.status_code == 200
    sum_data = sum_res.json()
    assert sum_data["session_id"] == sid
    assert sum_data["word_count"] > 0
    assert len(sum_data["recommendations"]) >= 1

    # 5. PPT export endpoint (title + 5 insights + recommendation = 7 slides)
    ppt_res = client.get(f"/api/export-ppt/{sid}")
    assert ppt_res.status_code == 200
    assert "presentation" in ppt_res.headers.get("content-type", "")
    prs = Presentation(io.BytesIO(ppt_res.content))
    assert len(prs.slides) == 7


def verify_live_url(base_url: str) -> None:
    base = base_url.rstrip("/")
    with httpx.Client(timeout=30.0, follow_redirects=True) as http:
        for path in ("/", "/health", "/docs", "/openapi.json"):
            r = http.get(f"{base}{path}")
            assert r.status_code == 200, f"GET {path} returned {r.status_code}"

        bad = http.post(
            f"{base}/api/upload-csv",
            files={"file": ("bad.txt", b"invalid", "text/plain")},
        )
        assert bad.status_code < 500, f"Invalid upload caused {bad.status_code}"

        sample = http.post(f"{base}/api/load-sample")
        assert sample.status_code == 200, f"/api/load-sample returned {sample.status_code}"
        sid = sample.json()["session_id"]

        query = http.post(
            f"{base}/api/query",
            json={"session_id": sid, "question": "Top countries by gross profit"},
        )
        assert query.status_code == 200, f"/api/query returned {query.status_code}"

        summary = http.post(f"{base}/api/summary", json={"session_id": sid})
        assert summary.status_code == 200, f"/api/summary returned {summary.status_code}"

        ppt = http.get(f"{base}/api/export-ppt/{sid}")
        assert ppt.status_code == 200, f"/api/export-ppt returned {ppt.status_code}"
        prs = Presentation(io.BytesIO(ppt.content))
        assert len(prs.slides) == 7, f"Expected 7 slides, got {len(prs.slides)}"

    print(f"All production checks passed on {base} (no 500 errors).")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python w8d4/test_deploy.py https://your-deployed-url")
        sys.exit(1)
    verify_live_url(sys.argv[1])
