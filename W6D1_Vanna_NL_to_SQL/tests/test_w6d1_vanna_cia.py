from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from api import app  # noqa: E402
from db_setup import ensure_tradesight_db  # noqa: E402
from main import TEST_NL_QUERIES_WITH_GROUND_TRUTH, frames_match  # noqa: E402
from vanna_service import TRAINING_QA_PAIRS, create_trained_vanna, validate_read_only_sql  # noqa: E402


def test_sqlite_star_schema_integrity(tmp_path: Path) -> None:
    """Verify tradesight.db star schema row counts and KPI view."""
    db_path = ensure_tradesight_db(db_path=tmp_path / "test_tradesight.db", force_rebuild=True)
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM fct_export_orders;").fetchone()[0] == 1250
        assert conn.execute("SELECT COUNT(*) FROM dim_customers;").fetchone()[0] == 50
        assert conn.execute("SELECT COUNT(*) FROM dim_products;").fetchone()[0] == 25
        assert conn.execute("SELECT COUNT(*) FROM dim_countries;").fetchone()[0] == 12
        kpi_row = conn.execute("SELECT total_orders FROM vw_c_suite_kpis;").fetchone()
        assert kpi_row[0] == 1250
    finally:
        conn.close()


def test_vanna_training_and_10_nl_queries(tmp_path: Path) -> None:
    """Verify Vanna trains on 5 Q&A pairs and passes all 10 manual SQL equivalence checks."""
    db_path = tmp_path / "vanna_test.db"
    store_path = tmp_path / "vanna_store.json"
    vn = create_trained_vanna(db_path=db_path, store_path=store_path, reset_store=True)

    train_df = vn.get_training_data()
    sql_pairs = train_df[train_df["training_data_type"] == "sql"]
    assert len(sql_pairs) == len(TRAINING_QA_PAIRS) == 5

    for spec in TEST_NL_QUERIES_WITH_GROUND_TRUTH:
        gen_sql = validate_read_only_sql(
            vn.generate_sql(question=spec["question"], allow_llm_to_see_data=False)
        )
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])
        assert frames_match(df_actual, df_expected), f"Mismatch on {spec['id']}: {spec['question']}"


def test_read_only_sql_safety_guard() -> None:
    """Ensure read-only validator accepts SELECT/WITH and blocks destructive statements."""
    assert validate_read_only_sql("SELECT COUNT(*) FROM fct_export_orders") == (
        "SELECT COUNT(*) FROM fct_export_orders;"
    )

    for bad_sql in (
        "DROP TABLE fct_export_orders;",
        "DELETE FROM fct_export_orders WHERE order_id = '1';",
        "UPDATE fct_export_orders SET gross_profit_inr = 0;",
        "SELECT 1; DROP TABLE dim_customers;",
        "",
    ):
        with pytest.raises(ValueError):
            validate_read_only_sql(bad_sql)


def test_cia_sql_analyst_endpoint_e2e() -> None:
    """Test GET /health and POST /cia/sql-analyst end-to-end via FastAPI TestClient."""
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["trained_qa_pairs"] == 5

    resp = client.post(
        "/cia/sql-analyst",
        json={
            "question": "Which top 5 destination countries delivered the highest gross profit in INR?",
            "execute": True,
            "max_rows": 5,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["row_count"] == 5
    assert "destination_country" in body["columns"]
    assert len(body["rows"]) == 5
    assert body["generated_sql"].upper().startswith("SELECT")

    dry_run = client.post(
        "/cia/sql-analyst",
        json={
            "question": "Compare Sea Freight and Air Cargo on average transit days and average profit margin percentage.",
            "execute": False,
        },
    )
    assert dry_run.status_code == 200
    assert dry_run.json()["row_count"] == 0
    assert dry_run.json()["rows"] == []

    invalid = client.post("/cia/sql-analyst", json={"question": "hi"})
    assert invalid.status_code == 422
