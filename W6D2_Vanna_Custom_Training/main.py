"""
W6D2: Vanna Training — Custom SQL Patterns Verification & End-to-End Runner

1. Builds `data/tradesight.db` Star Schema from TradeSight CSVs.
2. Trains `TradeSightCustomVanna` on 5 DDLs/views, 4 custom domain rules, and
   5 custom SQL pattern Q&A pairs (CTEs, window rankings, running sums, CASE, joins).
3. Tests 10 domain natural language queries and verifies SQL correctness manually
   against ground-truth reference SQL.
4. Tests the FastAPI `POST /cia/sql-analyst` endpoint end-to-end.
5. Exports verification reports and logs.
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi.testclient import TestClient

from api import app
from db_setup import DEFAULT_DB_PATH, ensure_tradesight_db
from vanna_trainer import (
    TRAINING_QA_PAIRS,
    create_custom_trained_vanna,
    detect_sql_patterns,
    validate_read_only_sql,
)

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
QUERY_RESULTS_TXT = RESULTS_DIR / "nl_query_10_custom_results.txt"
VERIFICATION_REPORT_MD = RESULTS_DIR / "custom_sql_verification_report.md"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "w6d2_vanna_log.txt"

TEST_CUSTOM_NL_QUERIES: list[dict[str, str]] = [
    {
        "id": "NL-01",
        "question": "Rank customers by realized revenue within each client tier and show the top 2 per tier.",
        "expected_sql": (
            "WITH tier_customers AS ("
            "SELECT c.client_tier, c.company_name, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.client_tier, c.company_name"
            "), ranked AS ("
            "SELECT client_tier, company_name, total_revenue_inr, "
            "RANK() OVER (PARTITION BY client_tier ORDER BY total_revenue_inr DESC) AS tier_rank "
            "FROM tier_customers"
            ") "
            "SELECT client_tier, company_name, total_revenue_inr, tier_rank "
            "FROM ranked WHERE tier_rank <= 2 "
            "ORDER BY client_tier ASC, tier_rank ASC;"
        ),
    },
    {
        "id": "NL-02",
        "question": "Calculate each destination country's share (%) of total gross profit in INR ordered descending.",
        "expected_sql": (
            "WITH country_profit AS ("
            "SELECT destination_country, COUNT(*) AS orders, "
            "ROUND(SUM(gross_profit_inr), 2) AS gross_profit_inr "
            "FROM fct_export_orders "
            "GROUP BY destination_country"
            ") "
            "SELECT destination_country, orders, gross_profit_inr, "
            "ROUND(gross_profit_inr * 100.0 / SUM(gross_profit_inr) OVER (), 2) AS profit_share_pct "
            "FROM country_profit "
            "ORDER BY gross_profit_inr DESC;"
        ),
    },
    {
        "id": "NL-03",
        "question": "Compare realized revenue and estimated export incentive benefit in INR for products requiring a special license versus those that do not.",
        "expected_sql": (
            "SELECT CASE WHEN p.requires_special_license = 1 "
            "THEN 'Special License Required' ELSE 'Standard Export' END AS licensing_group, "
            "COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr, "
            "ROUND(SUM(o.order_value_inr_realized * p.export_incentive_rate), 2) AS est_incentive_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY licensing_group "
            "ORDER BY realized_revenue_inr DESC;"
        ),
    },
    {
        "id": "NL-04",
        "question": "Summarize order count, realized revenue, and average shipping cost in INR across margin tiers.",
        "expected_sql": (
            "SELECT margin_tier, COUNT(*) AS orders, "
            "ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr, "
            "ROUND(AVG(shipping_cost_inr), 2) AS avg_shipping_cost_inr "
            "FROM fct_export_orders "
            "GROUP BY margin_tier "
            "ORDER BY orders DESC;"
        ),
    },
    {
        "id": "NL-05",
        "question": "Show monthly realized revenue in INR with a 3-month moving average ordered chronologically.",
        "expected_sql": (
            "WITH monthly AS ("
            "SELECT SUBSTR(order_date, 1, 7) AS order_month, "
            "ROUND(SUM(order_value_inr_realized), 2) AS monthly_revenue_inr "
            "FROM fct_export_orders "
            "GROUP BY order_month"
            ") "
            "SELECT order_month, monthly_revenue_inr, "
            "ROUND(AVG(monthly_revenue_inr) OVER (ORDER BY order_month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) "
            "AS rolling_3m_avg_inr "
            "FROM monthly "
            "ORDER BY order_month ASC;"
        ),
    },
    {
        "id": "NL-06",
        "question": "What is the total customs handling cost and average compliance delay days across compliance risk levels?",
        "expected_sql": (
            "SELECT compliance_risk_level, COUNT(*) AS orders, "
            "ROUND(SUM(customs_handling_inr), 2) AS total_customs_handling_inr, "
            "ROUND(AVG(compliance_delay_days), 2) AS avg_compliance_delay_days "
            "FROM fct_export_orders "
            "GROUP BY compliance_risk_level "
            "ORDER BY avg_compliance_delay_days DESC;"
        ),
    },
    {
        "id": "NL-07",
        "question": "Show order count, on-time delivery rate percentage, and average transit days for each origin port and shipping mode.",
        "expected_sql": (
            "SELECT origin_port, shipping_mode, COUNT(*) AS orders, "
            "ROUND(AVG(CASE WHEN actual_delivery_date IS NOT NULL THEN "
            "(CASE WHEN shipment_status = 'Delivered On-Time' THEN 100.0 ELSE 0.0 END) END), 2) AS on_time_rate_pct, "
            "ROUND(AVG(transit_days), 2) AS avg_transit_days "
            "FROM fct_export_orders "
            "GROUP BY origin_port, shipping_mode "
            "ORDER BY origin_port ASC, orders DESC;"
        ),
    },
    {
        "id": "NL-08",
        "question": "Compare total booked revenue, realized revenue, and customer count across payment terms.",
        "expected_sql": (
            "SELECT c.payment_terms, COUNT(DISTINCT o.customer_id) AS customer_count, "
            "COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_booked), 2) AS booked_revenue_inr, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.payment_terms "
            "ORDER BY realized_revenue_inr DESC;"
        ),
    },
    {
        "id": "NL-09",
        "question": "Find the top 5 orders with the largest negative FX loss where FX exposure tier is High Volatility.",
        "expected_sql": (
            "WITH volatile_losses AS ("
            "SELECT order_id, settlement_currency, fx_drift_pct, fx_gain_loss_inr, origin_port "
            "FROM fct_export_orders "
            "WHERE fx_exposure_tier = 'High Volatility (>3%)' AND fx_gain_loss_inr < 0"
            ") "
            "SELECT order_id, settlement_currency, fx_drift_pct, fx_gain_loss_inr, origin_port "
            "FROM volatile_losses "
            "ORDER BY fx_gain_loss_inr ASC LIMIT 5;"
        ),
    },
    {
        "id": "NL-10",
        "question": "Show yearly realized revenue in INR by product category ordered by year and revenue.",
        "expected_sql": (
            "WITH yearly_cat AS ("
            "SELECT SUBSTR(o.order_date, 1, 4) AS order_year, p.category, "
            "COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY order_year, p.category"
            ") "
            "SELECT order_year, category, orders, realized_revenue_inr "
            "FROM yearly_cat "
            "ORDER BY order_year ASC, realized_revenue_inr DESC;"
        ),
    },
]


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w6d2_vanna")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    fh.setFormatter(formatter)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(formatter)
    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


def frames_match(df_actual: pd.DataFrame, df_expected: pd.DataFrame) -> bool:
    """Verify exact value equivalence between generated SQL and manual reference SQL."""
    if df_actual.shape != df_expected.shape:
        return False
    a = df_actual.reset_index(drop=True)
    b = df_expected.reset_index(drop=True)
    a.columns = [str(c).lower() for c in a.columns]
    b.columns = [str(c).lower() for c in b.columns]
    if list(a.columns) != list(b.columns):
        return False
    for col in a.columns:
        if pd.api.types.is_numeric_dtype(a[col]) and pd.api.types.is_numeric_dtype(b[col]):
            if not (a[col].fillna(0).sub(b[col].fillna(0)).abs() < 1e-2).all():
                return False
        else:
            if not (a[col].astype(str) == b[col].astype(str)).all():
                return False
    return True


def main() -> int:
    """Run W6D2 custom SQL pattern training, 10-query check, and CIA E2E test."""
    logger = configure_logging()
    logger.info("Starting W6D2 Vanna Custom Domain SQL Patterns verification.")

    ensure_tradesight_db(DEFAULT_DB_PATH)
    vn = create_custom_trained_vanna(db_path=DEFAULT_DB_PATH, reset_store=True)
    training_df = vn.get_training_data()
    logger.info(
        "Vanna connected to '%s' and trained on %d total items (%d custom Q&A pairs).",
        DEFAULT_DB_PATH,
        len(training_df),
        len(TRAINING_QA_PAIRS),
    )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    txt_lines: list[str] = [
        "W6D2: Vanna Custom Domain SQL Patterns — 10 Query Outputs & Verification",
        f"Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 78,
        "",
    ]
    md_rows: list[dict[str, Any]] = []

    passed_count = 0
    for spec in TEST_CUSTOM_NL_QUERIES:
        qid = spec["id"]
        question = spec["question"]
        gen_sql = validate_read_only_sql(vn.generate_sql(question=question, allow_llm_to_see_data=False))
        patterns = ", ".join(detect_sql_patterns(gen_sql))
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])

        is_match = frames_match(df_actual, df_expected)
        status = "PASS" if is_match else "FAIL"
        if is_match:
            passed_count += 1

        md_rows.append(
            {
                "Query ID": qid,
                "Natural Language Question": question,
                "SQL Patterns Used": patterns,
                "Rows": len(df_actual),
                "Manual SQL Match": status,
            }
        )
        txt_lines.extend(
            [
                f"### {qid}: {question}",
                f"Patterns: {patterns} | Mode: {vn.last_generation_mode} | Verification: {status}",
                f"Generated SQL: {gen_sql}",
                df_actual.to_string(index=False),
                "-" * 78,
            ]
        )

    client = TestClient(app)
    health_resp = client.get("/health")
    e2e_resp = client.post(
        "/cia/sql-analyst",
        json={"question": TEST_CUSTOM_NL_QUERIES[0]["question"], "execute": True, "max_rows": 10},
    )
    e2e_json = e2e_resp.json()
    logger.info(
        "CIA Endpoint /health -> %d | POST /cia/sql-analyst -> %d (%d rows returned).",
        health_resp.status_code,
        e2e_resp.status_code,
        e2e_json.get("row_count", 0),
    )

    QUERY_RESULTS_TXT.write_text("\n".join(txt_lines), encoding="utf-8")

    summary_df = pd.DataFrame(md_rows)
    qa_train_md = "\n".join(
        f"{idx}. **{p['question']}**\n   ```sql\n   {p['sql']}\n   ```"
        for idx, p in enumerate(TRAINING_QA_PAIRS, start=1)
    )
    report_md = "\n".join(
        [
            "# W6D2: Vanna Custom Domain SQL Patterns — Verification Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Database: `data/tradesight.db` (`1,250` orders)*",
            "",
            "## 1. 5 Custom SQL Pattern Q&A Pairs Trained",
            qa_train_md,
            "",
            f"## 2. 10 Domain Natural Language Queries (`{passed_count}/10` Verified)",
            "",
            summary_df.to_markdown(index=False),
            "",
            "## 3. CIA Endpoint End-to-End Check (`POST /cia/sql-analyst`)",
            f"- `GET /health` HTTP Status: `{health_resp.status_code}` (`{health_resp.json()}`)",
            f"- `POST /cia/sql-analyst` HTTP Status: `{e2e_resp.status_code}` | Patterns: `{e2e_json.get('sql_patterns_used')}` | Rows: `{e2e_json.get('row_count')}` | Summary: `{e2e_json.get('summary')}`",
            "",
        ]
    )
    VERIFICATION_REPORT_MD.write_text(report_md, encoding="utf-8")
    logger.info("W6D2 verification complete: %d/10 custom SQL queries matched manual SQL.", passed_count)
    return 0 if passed_count == len(TEST_CUSTOM_NL_QUERIES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
