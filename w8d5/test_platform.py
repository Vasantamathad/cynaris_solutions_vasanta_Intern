import io
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from pptx import Presentation

W8D5_DIR = Path(__file__).resolve().parent
if str(W8D5_DIR) not in sys.path:
    sys.path.insert(0, str(W8D5_DIR))

from app import app  # noqa: E402

client = TestClient(app)


def test_health_and_docs():
    health = client.get("/health")
    assert health.status_code == 200
    data = health.json()
    assert data["status"] == "ok"
    assert data["version"] == "1.0.0"

    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json().get("paths", {})
    for route in ("/api/load-sample", "/api/upload-csv", "/api/query", "/api/summary", "/api/export-ppt/{session_id}"):
        assert route in paths


def test_dashboard_loads():
    res = client.get("/")
    assert res.status_code == 200
    html = res.text.lower()
    assert "chart.js" in html
    assert "/api/upload-csv" in html
    assert "/docs" in html


def test_bad_inputs_never_500():
    bad_ext = client.post("/api/upload-csv", files={"file": ("bad.txt", b"abc", "text/plain")})
    assert bad_ext.status_code == 400

    empty_csv = client.post("/api/upload-csv", files={"file": ("empty.csv", b"", "text/csv")})
    assert empty_csv.status_code == 400

    nan_csv = client.post(
        "/api/upload-csv",
        files={"file": ("nan.csv", b"region,profit\nSouth,\nNorth,\n", "text/csv")},
    )
    assert nan_csv.status_code < 500


def test_end_to_end_ai_data_platform():
    sample = client.post("/api/load-sample")
    assert sample.status_code == 200
    assert len(sample.json()["insights"]) == 5

    csv_bytes = (
        b"order_id,destination_country,origin_port,shipping_mode,order_value_inr_realized,gross_profit_inr,profit_margin_pct\n"
        b"ORD-1,UAE,Chennai Port (INMAA),Sea Freight,500000,120000,24.0\n"
        b"ORD-2,Germany,Ennore Port (INENR),Air Cargo,750000,180000,24.0\n"
        b"ORD-3,USA,Chennai Port (INMAA),Sea Freight,900000,210000,23.3\n"
    )
    up = client.post("/api/upload-csv", files={"file": ("orders.csv", csv_bytes, "text/csv")})
    assert up.status_code == 200
    sid = up.json()["session_id"]

    assert client.post("/api/query", json={"session_id": "invalid", "question": "profit"}).status_code == 404

    q_res = client.post("/api/query", json={"session_id": sid, "question": "Top countries by gross profit"})
    assert q_res.status_code == 200
    q_data = q_res.json()
    assert len(q_data["labels"]) > 0
    assert len(q_data["values"]) == len(q_data["labels"])

    s_res = client.post("/api/summary", json={"session_id": sid})
    assert s_res.status_code == 200
    assert s_res.json()["word_count"] > 0
    assert len(s_res.json()["recommendations"]) == 3

    ppt = client.get(f"/api/export-ppt/{sid}")
    assert ppt.status_code == 200
    prs = Presentation(io.BytesIO(ppt.content))
    assert len(prs.slides) == 7


def verify_live_url(base_url: str) -> None:
    base = base_url.rstrip("/")
    with httpx.Client(timeout=30.0, follow_redirects=True) as http:
        for path in ("/", "/health", "/docs", "/redoc", "/openapi.json"):
            r = http.get(f"{base}{path}")
            assert r.status_code == 200, f"GET {path} returned {r.status_code}"

        bad = http.post(f"{base}/api/upload-csv", files={"file": ("bad.txt", b"invalid", "text/plain")})
        assert bad.status_code < 500, f"Bad upload caused {bad.status_code}"

        sample = http.post(f"{base}/api/load-sample")
        assert sample.status_code == 200, f"/api/load-sample returned {sample.status_code}"
        sid = sample.json()["session_id"]

        q = http.post(f"{base}/api/query", json={"session_id": sid, "question": "Top countries by gross profit"})
        assert q.status_code == 200, f"/api/query returned {q.status_code}"

        s = http.post(f"{base}/api/summary", json={"session_id": sid})
        assert s.status_code == 200, f"/api/summary returned {s.status_code}"

        ppt = http.get(f"{base}/api/export-ppt/{sid}")
        assert ppt.status_code == 200, f"/api/export-ppt returned {ppt.status_code}"
        prs = Presentation(io.BytesIO(ppt.content))
        assert len(prs.slides) == 7, f"Expected 7 slides, got {len(prs.slides)}"

    print(f"All W8D5 live platform checks passed on {base} (zero 500 errors).")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python w8d5/test_platform.py https://your-deployed-url")
        sys.exit(1)
    verify_live_url(sys.argv[1])
