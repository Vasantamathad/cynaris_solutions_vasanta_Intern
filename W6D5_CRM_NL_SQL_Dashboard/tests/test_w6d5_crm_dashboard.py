"""
Unit and end-to-end integration tests for W6D5 NL SQL Dashboard on CRM Data.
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
from crm_db_setup import ensure_crm_databases  # noqa: E402
from main import TEST_CRM_NL_QUERIES, frames_match, render_crm_dashboard_png  # noqa: E402
from vanna_crm import (  # noqa: E402
    TRAINING_QA_PAIRS,
    create_crm_trained_vanna,
    recommend_crm_chart,
    validate_read_only_sql,
)


def test_crm_star_schema_and_postgres_seed(tmp_path: Path) -> None:
    """Verify indian_crm.db star schema row counts, view, and PostgreSQL seed."""
    db_file = tmp_path / "crm.db"
    pg_file = tmp_path / "init_crm.sql"
    ensure_crm_databases(db_path=db_file, pg_seed_path=pg_file, force_rebuild=True)

    assert db_file.exists()
    assert pg_file.exists()
    assert "CREATE VIEW IF NOT EXISTS vw_crm_pipeline_kpis" in pg_file.read_text(encoding="utf-8")

    conn = sqlite3.connect(db_file)
    try:
        assert conn.execute("SELECT COUNT(*) FROM crm_reps;").fetchone()[0] == 15
        assert conn.execute("SELECT COUNT(*) FROM crm_accounts;").fetchone()[0] == 200
        assert conn.execute("SELECT COUNT(*) FROM crm_deals;").fetchone()[0] == 1500
        assert conn.execute("SELECT COUNT(*) FROM crm_activities;").fetchone()[0] == 3000
        assert conn.execute("SELECT total_deals FROM vw_crm_pipeline_kpis;").fetchone()[0] == 1500
    finally:
        conn.close()


def test_vanna_crm_training_and_10_queries(tmp_path: Path) -> None:
    """Verify 5 CRM Q&A pairs and 10/10 manual SQL equivalence."""
    vn = create_crm_trained_vanna(
        db_path=tmp_path / "vanna_crm.db",
        store_path=tmp_path / "crm_store.json",
        reset_store=True,
    )

    train_df = vn.get_training_data()
    assert int((train_df["training_data_type"] == "sql").sum()) == len(TRAINING_QA_PAIRS) == 5

    for spec in TEST_CRM_NL_QUERIES:
        gen_sql = validate_read_only_sql(
            vn.generate_sql(question=spec["question"], allow_llm_to_see_data=False)
        )
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])
        assert frames_match(df_actual, df_expected), f"Mismatch on {spec['id']}: {spec['question']}"
        chart, takeaway = recommend_crm_chart(spec["question"], df_actual)
        assert chart in {"kpi_card", "funnel_bar", "line", "pie", "table"}
        assert len(takeaway) > 0


def test_read_only_sql_guard() -> None:
    """Ensure read-only guard accepts SELECT/WITH and rejects mutating queries."""
    assert validate_read_only_sql("SELECT * FROM vw_crm_pipeline_kpis") == "SELECT * FROM vw_crm_pipeline_kpis;"
    for bad_sql in (
        "DROP TABLE crm_deals;",
        "DELETE FROM crm_accounts;",
        "UPDATE crm_reps SET annual_quota_inr = 0;",
        "SELECT 1; DROP TABLE crm_activities;",
    ):
        with pytest.raises(ValueError):
            validate_read_only_sql(bad_sql)


def test_cia_endpoints_and_crm_dashboard_png(tmp_path: Path) -> None:
    """Verify GET /dashboard, GET /health, POST /cia/sql-analyst, and PNG export."""
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert "Indian B2B CRM" in dash.text

    resp = client.post(
        "/cia/sql-analyst",
        json={
            "question": "Compare industry won revenue in Cr and win rate % ordered descending.",
            "execute": True,
            "max_rows": 10,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["row_count"] == 7
    assert body["recommended_chart"] == "funnel_bar"

    png_path = render_crm_dashboard_png(client, out_png=tmp_path / "crm_dash.png")
    assert png_path.exists()
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
