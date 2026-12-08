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
from vanna_service import TRAINING_QA_PAIRS, create_trained_vanna, validate_read_only_sql

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
QUERY_RESULTS_TXT = RESULTS_DIR / "nl_query_10_results.txt"
VERIFICATION_REPORT_MD = RESULTS_DIR / "sql_verification_report.md"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "w6d1_vanna_log.txt"

# 10 natural language test queries paired with manually authored reference SQL.
TEST_NL_QUERIES_WITH_GROUND_TRUTH: list[dict[str, str]] = [
    {
        "id": "NL-01",
        "question": "List total realized revenue and order count for each product category ordered by revenue descending.",
        "expected_sql": (
            "SELECT p.category, COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr, "
            "ROUND(AVG(o.profit_margin_pct), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.category "
            "ORDER BY total_revenue_inr DESC;"
        ),
    },
    {
        "id": "NL-02",
        "question": "Which top 5 destination countries delivered the highest gross profit in INR?",
        "expected_sql": (
            "SELECT destination_country, COUNT(*) AS orders, "
            "ROUND(SUM(gross_profit_inr), 2) AS total_gross_profit_inr "
            "FROM fct_export_orders "
            "GROUP BY destination_country "
            "ORDER BY total_gross_profit_inr DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-03",
        "question": "What is the compliance exception rate percentage by Indian origin port?",
        "expected_sql": (
            "SELECT origin_port, COUNT(*) AS total_orders, "
            "ROUND(AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END), 2) "
            "AS compliance_exception_rate_pct "
            "FROM fct_export_orders "
            "GROUP BY origin_port "
            "ORDER BY compliance_exception_rate_pct DESC;"
        ),
    },
    {
        "id": "NL-04",
        "question": "Show net FX gain or loss in INR for each settlement currency from lowest to highest.",
        "expected_sql": (
            "SELECT settlement_currency, COUNT(*) AS orders, "
            "ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr "
            "FROM fct_export_orders "
            "GROUP BY settlement_currency "
            "ORDER BY net_fx_gain_loss_inr ASC;"
        ),
    },
    {
        "id": "NL-05",
        "question": "Which top 5 customers by company name generated the highest realized revenue in INR?",
        "expected_sql": (
            "SELECT c.company_name, c.country, COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.company_name, c.country "
            "ORDER BY total_revenue_inr DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-06",
        "question": "Compare Sea Freight and Air Cargo on average transit days and average profit margin percentage.",
        "expected_sql": (
            "SELECT shipping_mode, COUNT(*) AS orders, "
            "ROUND(AVG(transit_days), 2) AS avg_transit_days, "
            "ROUND(AVG(profit_margin_pct), 2) AS avg_profit_margin_pct "
            "FROM fct_export_orders "
            "GROUP BY shipping_mode "
            "ORDER BY orders DESC;"
        ),
    },
    {
        "id": "NL-07",
        "question": "How many orders and total gross profit came from each client tier?",
        "expected_sql": (
            "SELECT c.client_tier, COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.gross_profit_inr), 2) AS total_gross_profit_inr, "
            "ROUND(AVG(o.profit_margin_pct), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.client_tier "
            "ORDER BY total_gross_profit_inr DESC;"
        ),
    },
    {
        "id": "NL-08",
        "question": "List the top 5 products by total units sold along with their category.",
        "expected_sql": (
            "SELECT p.product_name, p.category, SUM(o.order_quantity) AS total_units_sold, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.product_name, p.category "
            "ORDER BY total_units_sold DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-09",
        "question": "What is the monthly order count and realized revenue in INR ordered chronologically?",
        "expected_sql": (
            "SELECT SUBSTR(order_date, 1, 7) AS order_month, COUNT(*) AS orders, "
            "ROUND(SUM(order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders "
            "GROUP BY order_month "
            "ORDER BY order_month ASC;"
        ),
    },
    {
        "id": "NL-10",
        "question": "Which orders are Customs Hold / Delayed and what are their destination countries and compliance flag types?",
        "expected_sql": (
            "SELECT order_id, origin_port, destination_country, compliance_flag_type, compliance_delay_days "
            "FROM fct_export_orders "
            "WHERE shipment_status = 'Customs Hold / Delayed' "
            "ORDER BY compliance_delay_days DESC, order_id ASC LIMIT 10;"
        ),
    },
]


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w6d1_vanna")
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
    """Verify exact data-value equivalence between Vanna SQL output and manual SQL output."""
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
    """Run W6D1 Vanna setup, 10-query manual verification, and CIA endpoint check."""
    logger = configure_logging()
    logger.info("Starting W6D1 Vanna NL-to-SQL setup and verification.")

    ensure_tradesight_db(DEFAULT_DB_PATH)
    vn = create_trained_vanna(db_path=DEFAULT_DB_PATH, reset_store=True)
    training_df = vn.get_training_data()
    logger.info(
        "Vanna connected to '%s' and trained on %d total items (%d Q&A pairs).",
        DEFAULT_DB_PATH,
        len(training_df),
        len(TRAINING_QA_PAIRS),
    )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    txt_lines: list[str] = [
        "W6D1: Vanna NL-to-SQL — 10 Natural Language Query Outputs & Verification",
        f"Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 78,
        "",
    ]
    md_rows: list[dict[str, Any]] = []

    passed_count = 0
    for spec in TEST_NL_QUERIES_WITH_GROUND_TRUTH:
        qid = spec["id"]
        question = spec["question"]
        gen_sql = validate_read_only_sql(vn.generate_sql(question=question, allow_llm_to_see_data=False))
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
                "Rows": len(df_actual),
                "Generation Mode": vn.last_generation_mode,
                "Manual SQL Match": status,
            }
        )
        txt_lines.extend(
            [
                f"### {qid}: {question}",
                f"Mode: {vn.last_generation_mode} | Verification: {status}",
                f"Generated SQL: {gen_sql}",
                df_actual.to_string(index=False),
                "-" * 78,
            ]
        )

    # End-to-end check against FastAPI POST /cia/sql-analyst
    client = TestClient(app)
    health_resp = client.get("/health")
    e2e_resp = client.post(
        "/cia/sql-analyst",
        json={"question": TEST_NL_QUERIES_WITH_GROUND_TRUTH[1]["question"], "execute": True, "max_rows": 5},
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
            "# W6D1: Vanna NL-to-SQL & CIA Endpoint Verification Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Database: `data/tradesight.db` (`1,250` orders)*",
            "",
            "## 1. 5 Training Q&A Pairs Loaded into Vanna",
            qa_train_md,
            "",
            f"## 2. 10 Natural Language Query Verification (`{passed_count}/10` Verified)",
            "",
            summary_df.to_markdown(index=False),
            "",
            "## 3. CIA Endpoint End-to-End Check (`POST /cia/sql-analyst`)",
            f"- `GET /health` HTTP Status: `{health_resp.status_code}` (`{health_resp.json()}`)",
            f"- `POST /cia/sql-analyst` HTTP Status: `{e2e_resp.status_code}` | Rows: `{e2e_json.get('row_count')}` | Summary: `{e2e_json.get('summary')}`",
            "",
        ]
    )
    VERIFICATION_REPORT_MD.write_text(report_md, encoding="utf-8")
    logger.info("Verification complete: %d/10 NL queries matched manual SQL.", passed_count)
    return 0 if passed_count == len(TEST_NL_QUERIES_WITH_GROUND_TRUTH) else 1

if __name__ == "__main__":
    raise SystemExit(main())
