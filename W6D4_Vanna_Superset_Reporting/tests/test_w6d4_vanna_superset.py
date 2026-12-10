"""
Unit and end-to-end integration tests for W6D4 Combining Vanna + Superset Reporting.
"""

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
from db_setup import ensure_exec_databases  # noqa: E402
from main import TEST_EXEC_NL_QUERIES, frames_match, render_executive_briefing_png  # noqa: E402
from vanna_exec import (  # noqa: E402
    TRAINING_QA_PAIRS,
    create_exec_trained_vanna,
    recommend_superset_chart,
    validate_read_only_sql,
)


def test_exec_sqlite_views_and_postgres_seed(tmp_path: Path) -> None:
    """Verify executive SQLite tables/views and PostgreSQL seed script creation."""
    db_file = tmp_path / "exec.db"
    pg_file = tmp_path / "init_exec.sql"
    ensure_exec_databases(db_path=db_file, pg_seed_path=pg_file, force_rebuild=True)

    assert db_file.exists()
    assert pg_file.exists()
    pg_text = pg_file.read_text(encoding="utf-8")
    assert "CREATE VIEW IF NOT EXISTS vw_c_suite_kpis" in pg_text

    conn = sqlite3.connect(db_file)
    try:
        assert conn.execute("SELECT total_orders FROM vw_c_suite_kpis;").fetchone()[0] == 1250
        assert conn.execute("SELECT COUNT(*) FROM vw_category_executive;").fetchone()[0] == 5
    finally:
        conn.close()


def test_vanna_exec_training_and_10_queries(tmp_path: Path) -> None:
    """Verify 5 executive Q&A training pairs and 10/10 manual SQL equivalence."""
    vn = create_exec_trained_vanna(
        db_path=tmp_path / "vanna_exec.db",
        store_path=tmp_path / "exec_store.json",
        reset_store=True,
    )

    train_df = vn.get_training_data()
    assert int((train_df["training_data_type"] == "sql").sum()) == len(TRAINING_QA_PAIRS) == 5

    for spec in TEST_EXEC_NL_QUERIES:
        gen_sql = validate_read_only_sql(
            vn.generate_sql(question=spec["question"], allow_llm_to_see_data=False)
        )
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])
        assert frames_match(df_actual, df_expected), f"Mismatch on {spec['id']}: {spec['question']}"
        chart_type, takeaway = recommend_superset_chart(spec["question"], df_actual)
        assert chart_type in {"big_number", "bar", "line", "pie", "table"}
        assert len(takeaway) > 0


def test_read_only_sql_safety_guard() -> None:
    """Verify read-only guard accepts SELECT/WITH and blocks unsafe SQL."""
    assert validate_read_only_sql("SELECT * FROM vw_c_suite_kpis") == "SELECT * FROM vw_c_suite_kpis;"
    for unsafe_sql in (
        "DROP VIEW vw_c_suite_kpis;",
        "DELETE FROM fct_export_orders;",
        "UPDATE dim_customers SET credit_limit_usd = 0;",
        "SELECT 1; DROP TABLE dim_products;",
    ):
        with pytest.raises(ValueError):
            validate_read_only_sql(unsafe_sql)


def test_cia_endpoints_and_executive_briefing_png(tmp_path: Path) -> None:
    """Test GET /health, POST /cia/sql-analyst, POST /cia/executive-briefing, and PNG output."""
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["trained_qa_pairs"] == 5

    resp = client.post(
        "/cia/sql-analyst",
        json={
            "question": "Show realized revenue, gross profit in Cr, and avg margin % by client tier.",
            "execute": True,
            "max_rows": 10,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["row_count"] == 4
    assert body["superset_chart_type"] == "table"
    assert len(body["executive_takeaway"]) > 0

    briefing = client.post("/cia/executive-briefing")
    assert briefing.status_code == 200
    b_json = briefing.json()
    assert b_json["panel_count"] == 4

    png_path = render_executive_briefing_png(b_json, out_png=tmp_path / "exec_briefing.png")
    assert png_path.exists()
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

