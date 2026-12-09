"""
Unit and integration tests for W6D3 Apache Superset BI SQL queries & PNG dashboard builder.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import main as w6d3  # noqa: E402


def test_sqlite_and_postgres_seed_creation(tmp_path: Path) -> None:
    """Verify SQLite star schema DB and PostgreSQL init script build cleanly."""
    db_file = tmp_path / "tradesight.db"
    pg_file = tmp_path / "init_postgres.sql"

    w6d3.build_sqlite_and_postgres_seed(db_path=db_file, pg_seed_path=pg_file)

    assert db_file.exists()
    assert pg_file.exists()
    pg_sql = pg_file.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS fct_export_orders" in pg_sql
    assert "INSERT INTO fct_export_orders VALUES" in pg_sql

    conn = sqlite3.connect(db_file)
    try:
        assert conn.execute("SELECT COUNT(*) FROM fct_export_orders;").fetchone()[0] == 1250
        assert conn.execute("SELECT COUNT(*) FROM dim_customers;").fetchone()[0] == 50
        assert conn.execute("SELECT COUNT(*) FROM dim_products;").fetchone()[0] == 25
    finally:
        conn.close()


def test_five_bi_sql_queries_and_dashboard_png_exports(tmp_path: Path) -> None:
    """Execute all 5 Superset BI SQL queries and verify both v1 and v2 PNG exports."""
    db_file = tmp_path / "bi.db"
    pg_file = tmp_path / "init_pg.sql"
    w6d3.build_sqlite_and_postgres_seed(db_path=db_file, pg_seed_path=pg_file)

    results = w6d3.run_bi_sql_queries(db_path=db_file, out_dir=tmp_path / "sql_results")
    assert len(results) == 5
    assert len(results["01_bar_category_revenue"]) == 5
    assert len(results["02_line_monthly_revenue"]) >= 12
    assert len(results["03_pie_currency_share"]) == 10
    assert len(results["04_metric_kpis"]) == 1
    assert len(results["05_table_port_sla_summary"]) == 6

    v1_png = tmp_path / "v1.png"
    v2_png = tmp_path / "v2.png"
    w6d3.export_dashboard_pngs(results, v1_path=v1_png, v2_path=v2_png)

    for png in (v1_png, v2_png):
        assert png.exists()
        assert png.stat().st_size > 50_000
        # Verify PNG magic header bytes
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
