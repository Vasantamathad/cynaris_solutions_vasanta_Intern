"""Read-only SQL analyst and endpoint tests against the TradeSight database."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import sqlglot
from fastapi.testclient import TestClient

W7D4_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W7D4_DIR.parent
if str(W7D4_DIR) not in sys.path:
    sys.path.insert(0, str(W7D4_DIR))

from app import DEFAULT_DATABASE_PATH, create_app  # noqa: E402
from sql_analyst import (  # noqa: E402
    MAX_ROWS,
    TRAINING_PAIRS,
    UnsafeQueryError,
    execute_read_only_sql,
    get_schema_ddl,
    validate_read_only_sql,
)

DATABASE_PATH = REPO_ROOT / "W6D1_Vanna_NL_to_SQL" / "data" / "tradesight.db"

QUERY_CASES = (
    (
        "What are the top destination countries by realized revenue?",
        """
        SELECT destination_country,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders GROUP BY destination_country
        ORDER BY realized_revenue_inr DESC LIMIT 10
        """,
    ),
    (
        "Which five customers generated the most gross profit?",
        """
        SELECT c.company_name,
               ROUND(SUM(o.gross_profit_inr), 2) AS gross_profit_inr
        FROM fct_export_orders AS o
        JOIN dim_customers AS c ON c.customer_id = o.customer_id
        GROUP BY c.company_name ORDER BY gross_profit_inr DESC LIMIT 5
        """,
    ),
    (
        "Show monthly realized revenue for 2025.",
        """
        SELECT strftime('%Y-%m', order_date) AS order_month,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        WHERE order_date >= '2025-01-01' AND order_date < '2026-01-01'
        GROUP BY order_month ORDER BY order_month
        """,
    ),
    (
        "What is the net foreign-exchange gain or loss by Indian origin port?",
        """
        SELECT origin_port,
               ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr
        FROM fct_export_orders
        GROUP BY origin_port ORDER BY net_fx_gain_loss_inr
        """,
    ),
    (
        "Compare on-time delivery rates across shipping modes.",
        """
        SELECT shipping_mode,
               ROUND(
                   100.0 * AVG(CASE WHEN is_delayed = 0 THEN 1.0 ELSE 0.0 END),
                   2
               ) AS on_time_delivery_pct
        FROM fct_export_orders
        GROUP BY shipping_mode ORDER BY on_time_delivery_pct DESC
        """,
    ),
    (
        "Which five products generated the most realized revenue?",
        """
        SELECT p.product_name,
               ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders AS o
        JOIN dim_products AS p ON p.product_id = o.product_id
        GROUP BY p.product_name ORDER BY realized_revenue_inr DESC LIMIT 5
        """,
    ),
    (
        "What is the average transit time by destination country?",
        """
        SELECT destination_country, ROUND(AVG(transit_days), 2) AS avg_transit_days
        FROM fct_export_orders
        GROUP BY destination_country ORDER BY avg_transit_days DESC
        """,
    ),
    (
        "How many flagged orders are there for each compliance issue?",
        """
        SELECT compliance_flag_type, COUNT(*) AS order_count
        FROM fct_export_orders
        WHERE COALESCE(compliance_flag_type, 'None') <> 'None'
        GROUP BY compliance_flag_type ORDER BY order_count DESC
        """,
    ),
    (
        "Show realized revenue by settlement currency.",
        """
        SELECT settlement_currency,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        GROUP BY settlement_currency ORDER BY realized_revenue_inr DESC
        """,
    ),
    (
        "How many delayed orders were dispatched each month in 2025?",
        """
        SELECT strftime('%Y-%m', dispatch_date) AS dispatch_month,
               COUNT(*) AS delayed_order_count
        FROM fct_export_orders
        WHERE is_delayed = 1
          AND dispatch_date >= '2025-01-01'
          AND dispatch_date < '2026-01-01'
        GROUP BY dispatch_month ORDER BY dispatch_month
        """,
    ),
)


class FixedSQLGenerator:
    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers
        self.questions: list[str] = []

    def generate_sql(self, question: str) -> str:
        self.questions.append(question)
        return self.answers[question]


@pytest.fixture(scope="module")
def database_path() -> Path:
    path = DEFAULT_DATABASE_PATH
    if not path.is_file():
        pytest.skip(f"TradeSight SQLite database is unavailable: {path}")
    return path


def test_vanna_training_contains_five_question_sql_pairs() -> None:
    assert len(TRAINING_PAIRS) == 5
    assert all(question.strip() and sql.strip() for question, sql in TRAINING_PAIRS)


def test_training_schema_matches_approved_database_tables(database_path: Path) -> None:
    ddl = get_schema_ddl(database_path)
    for table in ("dim_countries", "dim_customers", "dim_products", "fct_export_orders"):
        assert f"CREATE TABLE {table}" in ddl


def test_ten_natural_language_queries_execute_end_to_end(database_path: Path) -> None:
    answers = {question: sql for question, sql in QUERY_CASES}
    generator = FixedSQLGenerator(answers)
    client = TestClient(create_app(database_path=database_path, generator=generator))

    for question, expected_sql in QUERY_CASES:
        response = client.post("/cia/sql-analyst", json={"question": question})
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        assert body["question"] == question
        assert body["columns"]
        assert body["rows"]
        assert body["row_count"] == len(body["rows"])
        assert body["truncated"] is False
        expected_query = sqlglot.parse_one(expected_sql, read="sqlite")
        actual_query = sqlglot.parse_one(body["sql"], read="sqlite")
        expected_query.set("limit", actual_query.args.get("limit"))
        assert actual_query == expected_query

    assert generator.questions == [question for question, _ in QUERY_CASES]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM fct_export_orders",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM fct_export_orders; DROP TABLE dim_customers",
        "SELECT 1",
    ],
)
def test_read_only_guard_rejects_unsafe_or_unscoped_sql(sql: str) -> None:
    with pytest.raises(UnsafeQueryError):
        validate_read_only_sql(sql)


def test_query_limit_is_capped_and_results_are_truncated(database_path: Path) -> None:
    result = execute_read_only_sql(
        database_path,
        "SELECT order_id FROM fct_export_orders LIMIT 50000",
    )
    assert "LIMIT 501" in result["sql"]
    assert result["row_count"] == MAX_ROWS
    assert result["truncated"] is True


def test_endpoint_reports_missing_vanna_configuration(
    database_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = TestClient(create_app(database_path=database_path))

    response = client.post(
        "/cia/sql-analyst",
        json={"question": "Show realized revenue by country"},
    )
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["detail"]
