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
from main import TEST_CUSTOM_NL_QUERIES, frames_match  # noqa: E402
from vanna_trainer import (  # noqa: E402
    TRAINING_QA_PAIRS,
    create_custom_trained_vanna,
    detect_sql_patterns,
    validate_read_only_sql,
)


def test_sqlite_star_schema_and_views(tmp_path: Path) -> None:
    """Verify tradesight.db star schema tables and KPI view populate accurately."""
    db_path = ensure_tradesight_db(db_path=tmp_path / "w6d2_test.db", force_rebuild=True)
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM fct_export_orders;").fetchone()[0] == 1250
        assert conn.execute("SELECT COUNT(*) FROM dim_customers;").fetchone()[0] == 50
        assert conn.execute("SELECT COUNT(*) FROM dim_products;").fetchone()[0] == 25
        assert conn.execute("SELECT COUNT(*) FROM dim_countries;").fetchone()[0] == 12
        assert conn.execute("SELECT total_orders FROM vw_c_suite_kpis;").fetchone()[0] == 1250
    finally:
        conn.close()


def test_custom_vanna_training_and_10_queries(tmp_path: Path) -> None:
    """Verify 5 custom Q&A training pairs and all 10 domain SQL queries against manual SQL."""
    vn = create_custom_trained_vanna(
        db_path=tmp_path / "vanna_custom.db",
        store_path=tmp_path / "custom_store.json",
        reset_store=True,
    )

    train_df = vn.get_training_data()
    assert int((train_df["training_data_type"] == "sql").sum()) == len(TRAINING_QA_PAIRS) == 5
    assert int((train_df["training_data_type"] == "ddl").sum()) == 5
    assert int((train_df["training_data_type"] == "documentation").sum()) == 4

    for spec in TEST_CUSTOM_NL_QUERIES:
        gen_sql = validate_read_only_sql(
            vn.generate_sql(question=spec["question"], allow_llm_to_see_data=False)
        )
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])
        assert frames_match(df_actual, df_expected), f"Mismatch on {spec['id']}: {spec['question']}"

    # NL-01 explicitly exercises CTE + Window Ranking
    nl01_sql = vn.generate_sql(question=TEST_CUSTOM_NL_QUERIES[0]["question"], allow_llm_to_see_data=False)
    patterns = detect_sql_patterns(nl01_sql)
    assert "CTE (WITH)" in patterns
    assert "Window Function (OVER)" in patterns


def test_read_only_sql_guard() -> None:
    """Confirm read-only guard accepts CTEs/SELECT and blocks destructive queries."""
    assert validate_read_only_sql("WITH x AS (SELECT 1 AS a) SELECT a FROM x") == (
        "WITH x AS (SELECT 1 AS a) SELECT a FROM x;"
    )
    for unsafe_sql in (
        "DROP TABLE fct_export_orders;",
        "DELETE FROM dim_customers;",
        "INSERT INTO dim_countries VALUES ('X','X','X','USD',1);",
        "SELECT 1; SELECT 2;",
    ):
        with pytest.raises(ValueError):
            validate_read_only_sql(unsafe_sql)


def test_cia_endpoint_custom_patterns_e2e() -> None:
    """Test GET /, GET /health, and POST /cia/sql-analyst end-to-end."""
    client = TestClient(app)

    root_resp = client.get("/", follow_redirects=False)
    assert root_resp.status_code in {302, 307}

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["custom_patterns_enabled"] is True
    assert health.json()["trained_qa_pairs"] == 5

    resp = client.post(
        "/cia/sql-analyst",
        json={
            "question": "Rank customers by realized revenue within each client tier and show the top 2 per tier.",
            "execute": True,
            "max_rows": 20,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["row_count"] == 8  # top 2 customers x 4 client tiers
    assert "CTE (WITH)" in body["sql_patterns_used"]
    assert "Window Function (OVER)" in body["sql_patterns_used"]
    assert len(body["matched_training_examples"]) > 0

    dry_run = client.post(
        "/cia/sql-analyst",
        json={
            "question": "Calculate each destination country's share (%) of total gross profit in INR ordered descending.",
            "execute": False,
        },
    )
    assert dry_run.status_code == 200
    assert dry_run.json()["row_count"] == 0
    assert dry_run.json()["rows"] == []

    bad = client.post("/cia/sql-analyst", json={"question": "x"})
    assert bad.status_code == 422
