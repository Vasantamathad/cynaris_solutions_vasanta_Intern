"""Live W7D4 runner: trains Vanna on 5 Q&A pairs, runs 10 queries via POST /cia/sql-analyst, and verifies SQL correctness."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi.testclient import TestClient

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from app import DEFAULT_DATABASE_PATH, create_app  # noqa: E402
from sql_analyst import (  # noqa: E402
    TRAINING_PAIRS,
    VannaSQLGenerator,
    execute_read_only_sql,
)

TEN_VERIFICATION_QUERIES: tuple[tuple[str, str], ...] = (
    (
        "What are the top destination countries by realized revenue?",
        """
        SELECT destination_country,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        GROUP BY destination_country
        ORDER BY realized_revenue_inr DESC
        LIMIT 10
        """,
    ),
    (
        "Which five customers generated the most gross profit?",
        """
        SELECT c.company_name,
               ROUND(SUM(o.gross_profit_inr), 2) AS gross_profit_inr
        FROM fct_export_orders AS o
        JOIN dim_customers AS c ON c.customer_id = o.customer_id
        GROUP BY c.company_name
        ORDER BY gross_profit_inr DESC
        LIMIT 5
        """,
    ),
    (
        "Show monthly realized revenue for 2025.",
        """
        SELECT strftime('%Y-%m', order_date) AS order_month,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        WHERE order_date >= '2025-01-01' AND order_date < '2026-01-01'
        GROUP BY order_month
        ORDER BY order_month
        """,
    ),
    (
        "What is the net foreign-exchange gain or loss by Indian origin port?",
        """
        SELECT origin_port,
               ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr
        FROM fct_export_orders
        GROUP BY origin_port
        ORDER BY net_fx_gain_loss_inr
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
        GROUP BY shipping_mode
        ORDER BY on_time_delivery_pct DESC
        """,
    ),
    (
        "Which five products generated the most realized revenue?",
        """
        SELECT p.product_name,
               ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders AS o
        JOIN dim_products AS p ON p.product_id = o.product_id
        GROUP BY p.product_name
        ORDER BY realized_revenue_inr DESC
        LIMIT 5
        """,
    ),
    (
        "What is the average transit time by destination country?",
        """
        SELECT destination_country,
               ROUND(AVG(transit_days), 2) AS avg_transit_days
        FROM fct_export_orders
        GROUP BY destination_country
        ORDER BY avg_transit_days DESC
        """,
    ),
    (
        "How many flagged orders are there for each compliance issue?",
        """
        SELECT compliance_flag_type, COUNT(*) AS order_count
        FROM fct_export_orders
        WHERE COALESCE(compliance_flag_type, 'None') <> 'None'
        GROUP BY compliance_flag_type
        ORDER BY order_count DESC
        """,
    ),
    (
        "Show realized revenue by settlement currency.",
        """
        SELECT settlement_currency,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        GROUP BY settlement_currency
        ORDER BY realized_revenue_inr DESC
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
        GROUP BY dispatch_month
        ORDER BY dispatch_month
        """,
    ),
)


def _load_env_keys() -> tuple[str, str, str]:
    load_dotenv(PACKAGE_DIR / ".env")
    w5d1_env = PACKAGE_DIR.parent / "W5D1_PandasAI" / ".env"
    if w5d1_env.exists():
        load_dotenv(w5d1_env, override=False)

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if openai_key and openai_key != "your_api_key_here":
        return "openai", openai_key, os.getenv("VANNA_MODEL", "gpt-4o-mini")
    if gemini_key:
        return "gemini", gemini_key, os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    raise RuntimeError(
        "No OPENAI_API_KEY or GEMINI_API_KEY configured. Set one in W7D4_CIA_VannaSQL/.env or environment."
    )


def _normalize_rows(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return [tuple(row.values()) for row in rows]


def main() -> int:
    db_path = Path(os.getenv("CIA_SQLITE_PATH") or DEFAULT_DATABASE_PATH).resolve()
    provider, api_key, model = _load_env_keys()

    print(f"Database: {db_path}")
    print(f"Initializing Vanna ({provider}, model={model}) and training on {len(TRAINING_PAIRS)} Q&A pairs...")
    generator = VannaSQLGenerator(
        database_path=db_path,
        api_key=api_key,
        model=model,
        provider=provider,
    )

    client = TestClient(create_app(database_path=db_path, generator=generator))
    health = client.get("/health").json()
    print(f"Health check: {health}")

    results: list[dict[str, Any]] = []
    passed_count = 0
    exact_match_count = 0

    for idx, (question, manual_sql) in enumerate(TEN_VERIFICATION_QUERIES, start=1):
        print(f"\n[Q{idx}/10] {question}")
        expected = execute_read_only_sql(db_path, manual_sql)
        resp = client.post("/cia/sql-analyst", json={"question": question})

        if resp.status_code != 200:
            print(f"  -> FAILED ({resp.status_code}): {resp.text}")
            results.append(
                {
                    "index": idx,
                    "question": question,
                    "status": "failed",
                    "error": resp.text,
                    "manual_sql": expected["sql"],
                    "manual_row_count": expected["row_count"],
                }
            )
            continue

        body = resp.json()
        passed_count += 1
        values_match = _normalize_rows(body["rows"]) == _normalize_rows(expected["rows"])
        if values_match:
            exact_match_count += 1

        print(f"  -> Vanna SQL: {body['sql']}")
        print(f"  -> Rows: {body['row_count']} | Matches manual SQL output: {values_match}")
        results.append(
            {
                "index": idx,
                "question": question,
                "status": "success",
                "vanna_sql": body["sql"],
                "vanna_row_count": body["row_count"],
                "vanna_preview": body["rows"][:3],
                "manual_sql": expected["sql"],
                "manual_row_count": expected["row_count"],
                "manual_preview": expected["rows"][:3],
                "exact_row_match": values_match,
            }
        )

    reports_dir = PACKAGE_DIR / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "vanna_10_queries_results.json"
    json_path.write_text(
        json.dumps(
            {
                "provider": provider,
                "model": model,
                "database": str(db_path.name),
                "training_pairs_count": len(TRAINING_PAIRS),
                "queries_succeeded": passed_count,
                "exact_manual_matches": exact_match_count,
                "results": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    md_lines = [
        "# W7D4: Vanna 10-Query Verification Report",
        "",
        f"- **Provider / Model:** `{provider}` / `{model}`",
        f"- **Database:** `{db_path.name}`",
        f"- **Training Q&A Pairs:** {len(TRAINING_PAIRS)}",
        f"- **Endpoint E2E Succeeded:** {passed_count}/10",
        f"- **Exact Output Match vs Manual SQL:** {exact_match_count}/10",
        "",
        "| # | Question | Status | Rows | Matches Manual SQL |",
        "|---|---|---|---:|---|",
    ]
    for item in results:
        row_cnt = item.get("vanna_row_count", 0)
        match_flag = item.get("exact_row_match", False)
        md_lines.append(
            f"| Q{item['index']} | {item['question']} | {item['status']} | {row_cnt} | {match_flag} |"
        )
    md_path = reports_dir / "vanna_10_queries_report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print("\n" + "=" * 68)
    print(f"Endpoint E2E succeeded: {passed_count}/10 | Exact manual SQL matches: {exact_match_count}/10")
    print(f"Saved report: {md_path}")
    print(f"Saved JSON:   {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
