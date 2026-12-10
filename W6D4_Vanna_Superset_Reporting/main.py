"""
W6D4: Combining Vanna + Superset for Executive Reporting — Verification Runner

1. Builds `data/tradesight_exec.db` + `data/init_postgres_exec.sql`.
2. Trains `TradeSightExecVanna` on 5 DDLs/views, 4 executive glossary rules,
   and 5 executive BI Q&A pairs.
3. Tests 10 natural language executive queries and manually verifies SQL accuracy
   against ground-truth SQLite reference queries.
4. Exports Superset-ready datasets (`results/superset_datasets/*.csv`) and renders
   `results/vanna_superset_executive_briefing.png` directly from Vanna outputs.
5. Verifies `GET /health`, `POST /cia/sql-analyst`, and `POST /cia/executive-briefing`.
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import pandas as pd
import seaborn as sns
from fastapi.testclient import TestClient

from api import app
from db_setup import DEFAULT_DB_PATH, DEFAULT_PG_SEED_PATH, ensure_exec_databases
from vanna_exec import (
    TRAINING_QA_PAIRS,
    create_exec_trained_vanna,
    recommend_superset_chart,
    validate_read_only_sql,
)

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
SUPERSET_CSV_DIR = RESULTS_DIR / "superset_datasets"
QUERY_RESULTS_TXT = RESULTS_DIR / "nl_query_10_exec_results.txt"
VERIFICATION_REPORT_MD = RESULTS_DIR / "executive_sql_verification_report.md"
EXEC_DASHBOARD_PNG = RESULTS_DIR / "vanna_superset_executive_briefing.png"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "w6d4_vanna_superset_log.txt"

TEST_EXEC_NL_QUERIES: list[dict[str, str]] = [
    {
        "id": "NL-01",
        "question": "Show realized revenue, gross profit in Cr, and avg margin % by client tier.",
        "expected_sql": (
            "SELECT c.client_tier, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(o.gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr, "
            "ROUND(CAST(AVG(o.profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.client_tier "
            "ORDER BY gross_profit_inr_cr DESC;"
        ),
    },
    {
        "id": "NL-02",
        "question": "Break down realized revenue in Cr and avg margin % by customer region.",
        "expected_sql": (
            "SELECT c.region AS customer_region, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(AVG(o.profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.region "
            "ORDER BY realized_revenue_inr_cr DESC;"
        ),
    },
    {
        "id": "NL-03",
        "question": "Show the top 5 destination countries by gross profit in Cr and profit share (%).",
        "expected_sql": (
            "WITH country_totals AS ("
            "SELECT destination_country, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr "
            "FROM fct_export_orders "
            "GROUP BY destination_country"
            ") "
            "SELECT destination_country, orders, gross_profit_inr_cr, "
            "ROUND(CAST(gross_profit_inr_cr * 100.0 / SUM(gross_profit_inr_cr) OVER () AS NUMERIC), 2) AS profit_share_pct "
            "FROM country_totals "
            "ORDER BY gross_profit_inr_cr DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-04",
        "question": "Summarize quarterly realized revenue and gross profit trends in Cr ordered chronologically.",
        "expected_sql": (
            "SELECT SUBSTR(order_date, 1, 4) || '-Q' || "
            "((CAST(SUBSTR(order_date, 6, 2) AS INTEGER) - 1) / 3 + 1) AS order_quarter, "
            "COUNT(order_id) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr "
            "FROM fct_export_orders "
            "GROUP BY order_quarter "
            "ORDER BY order_quarter ASC;"
        ),
    },
    {
        "id": "NL-05",
        "question": "Compare FX exposure tiers by order count and net FX gain/loss in Lakhs.",
        "expected_sql": (
            "SELECT fx_exposure_tier, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_inr_lakhs, "
            "ROUND(CAST(AVG(ABS(fx_drift_pct)) AS NUMERIC), 3) AS avg_abs_drift_pct "
            "FROM fct_export_orders "
            "GROUP BY fx_exposure_tier "
            "ORDER BY net_fx_inr_lakhs ASC;"
        ),
    },
    {
        "id": "NL-06",
        "question": "Calculate estimated RoDTEP export incentive benefits in Lakhs by product category.",
        "expected_sql": (
            "SELECT p.category AS product_category, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(o.order_value_inr_realized * p.export_incentive_rate) / 100000.0 AS NUMERIC), 2) "
            "AS est_incentive_inr_lakhs "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.category "
            "ORDER BY est_incentive_inr_lakhs DESC;"
        ),
    },
    {
        "id": "NL-07",
        "question": "Compare origin port and shipping mode on revenue in Cr, transit days, and compliance exception %.",
        "expected_sql": (
            "SELECT origin_port, shipping_mode, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS revenue_inr_cr, "
            "ROUND(CAST(AVG(transit_days) AS NUMERIC), 2) AS avg_transit_days, "
            "ROUND(CAST(AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END) AS NUMERIC), 2) "
            "AS compliance_exception_pct "
            "FROM fct_export_orders "
            "GROUP BY origin_port, shipping_mode "
            "ORDER BY origin_port ASC, orders DESC;"
        ),
    },
    {
        "id": "NL-08",
        "question": "Identify the top 5 key account customers by realized revenue in Cr and gross profit in Lakhs.",
        "expected_sql": (
            "SELECT c.company_name, c.client_tier, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(o.gross_profit_inr) / 100000.0 AS NUMERIC), 2) AS gross_profit_inr_lakhs "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.company_name, c.client_tier "
            "ORDER BY realized_revenue_inr_cr DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-09",
        "question": "Evaluate customs handling cost in Lakhs and average delay days by compliance risk level.",
        "expected_sql": (
            "SELECT compliance_risk_level, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(customs_handling_inr) / 100000.0 AS NUMERIC), 2) AS customs_cost_inr_lakhs, "
            "ROUND(CAST(AVG(compliance_delay_days) AS NUMERIC), 2) AS avg_compliance_delay_days "
            "FROM fct_export_orders "
            "GROUP BY compliance_risk_level "
            "ORDER BY avg_compliance_delay_days DESC;"
        ),
    },
    {
        "id": "NL-10",
        "question": "Summarize order distribution, realized revenue in Cr, and average margin % across margin tiers.",
        "expected_sql": (
            "SELECT margin_tier, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(AVG(profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct "
            "FROM fct_export_orders "
            "GROUP BY margin_tier "
            "ORDER BY avg_margin_pct DESC;"
        ),
    },
]


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w6d4_vanna_superset")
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
    """Verify exact value parity between Vanna SQL output and manual reference SQL."""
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


def render_executive_briefing_png(
    briefing_payload: dict[str, Any],
    out_png: Path = EXEC_DASHBOARD_PNG,
) -> Path:
    """Render a 4-panel Executive Reporting PNG directly from `/cia/executive-briefing` JSON."""
    sns.set_theme(style="whitegrid", context="notebook")
    out_png.parent.mkdir(parents=True, exist_ok=True)

    panels = briefing_payload["panels"]
    kpi_row = panels[0]["rows"][0]
    df_tier = pd.DataFrame(panels[1]["rows"])
    df_qtr = pd.DataFrame(panels[2]["rows"])
    df_port = pd.DataFrame(panels[3]["rows"])

    fig = plt.figure(figsize=(18, 11.5), facecolor="#F8FAFC")
    gs = gridspec.GridSpec(3, 2, height_ratios=[0.65, 1.35, 1.35], hspace=0.44, wspace=0.22)
    fig.suptitle(
        "W6D4: TradeSight Executive Briefing (Vanna NL-to-SQL + Superset BI Pipeline)",
        fontsize=16.5,
        fontweight="bold",
        color="#0F172A",
        y=0.97,
    )

    ax_kpi = fig.add_subplot(gs[0, :])
    ax_kpi.axis("off")
    cards = [
        ("REALIZED REVENUE", f"INR {float(kpi_row['realized_revenue_inr_cr']):.2f} Cr", f"{int(kpi_row['total_orders']):,} Orders", "#1E293B", "#38BDF8"),
        ("GROSS PROFIT & MARGIN", f"INR {float(kpi_row['gross_profit_inr_cr']):.2f} Cr", f"Avg Margin: {float(kpi_row['avg_margin_pct']):.2f}%", "#1E293B", "#4ADE80"),
        ("NET FX VARIANCE", f"INR {float(kpi_row['net_fx_impact_inr_lakhs']):.2f} L", "Treasury Hedge Monitor", "#450A0A", "#F87171"),
        ("ON-TIME DELIVERY SLA", f"{float(kpi_row['on_time_delivery_pct']):.2f}%", "Delivered Shipments", "#1E293B", "#FACC15"),
    ]
    for idx, (label, val, sub, bg, fg) in enumerate(cards):
        x0 = 0.01 + idx * 0.247
        ax_kpi.add_patch(Rectangle((x0, 0.06), 0.232, 0.88, facecolor=bg, edgecolor="#475569", linewidth=1.2))
        ax_kpi.text(x0 + 0.116, 0.74, label, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#CBD5E1")
        ax_kpi.text(x0 + 0.116, 0.46, val, ha="center", va="center", fontsize=17, fontweight="bold", color=fg)
        ax_kpi.text(x0 + 0.116, 0.18, sub, ha="center", va="center", fontsize=8.5, color="#E2E8F0")

    ax_bar = fig.add_subplot(gs[1, 0])
    sns.barplot(data=df_tier, x="client_tier", y="gross_profit_inr_cr", palette="Blues_d", hue="client_tier", legend=False, ax=ax_bar)
    for idx, (_, row) in enumerate(df_tier.reset_index(drop=True).iterrows()):
        h = float(row["gross_profit_inr_cr"])
        ax_bar.text(idx, h + 0.35, f"{h:.2f} Cr\n({float(row['avg_margin_pct']):.1f}%)", ha="center", va="bottom", fontsize=8, fontweight="bold")
    ax_bar.set_ylim(0, float(df_tier["gross_profit_inr_cr"].max()) * 1.25)
    ax_bar.set_title("BAR CHART (Vanna -> Superset): Gross Profit by Client Tier", fontweight="bold")
    ax_bar.set_xlabel("")
    ax_bar.set_ylabel("Gross Profit (INR Cr)")
    ax_bar.tick_params(axis="x", rotation=10)

    ax_line = fig.add_subplot(gs[1, 1])
    ax_line.plot(df_qtr["order_quarter"], df_qtr["realized_revenue_inr_cr"], marker="o", linewidth=2.2, color="#2563EB", label="Realized Revenue (Cr)")
    ax_line.plot(df_qtr["order_quarter"], df_qtr["gross_profit_inr_cr"], marker="s", linewidth=2.0, color="#16A34A", label="Gross Profit (Cr)")
    ax_line.set_title("LINE CHART (Vanna -> Superset): Quarterly Revenue & Profit", fontweight="bold")
    ax_line.set_ylabel("INR Crores")
    ax_line.legend(loc="upper left", fontsize=8.5)

    ax_risk = fig.add_subplot(gs[2, 0])
    df_port_plot = df_port.copy()
    df_port_plot["route"] = df_port_plot["origin_port"].str.replace(" Port ", "\n", regex=False)
    sns.barplot(data=df_port_plot, x="route", y="compliance_exception_pct", hue="shipping_mode", palette="Set2", ax=ax_risk)
    ax_risk.set_ylim(0, float(df_port_plot["compliance_exception_pct"].max()) * 1.28)
    ax_risk.legend(title="Shipping Mode", loc="upper right", ncol=2, fontsize=8)
    ax_risk.set_title("GROUPED BAR (Superset): Compliance Exception % by Port & Mode", fontweight="bold")
    ax_risk.set_xlabel("")
    ax_risk.set_ylabel("Exception Rate (%)")

    ax_tbl = fig.add_subplot(gs[2, 1])
    ax_tbl.axis("off")
    ax_tbl.set_title("TABLE (Superset Dataset): Port & Shipping Mode Executive Matrix", fontweight="bold", pad=8)
    cols = ["origin_port", "shipping_mode", "orders", "revenue_inr_cr", "avg_transit_days", "compliance_exception_pct"]
    tbl = ax_tbl.table(
        cellText=df_port[cols].astype(str).values.tolist(),
        colLabels=["Origin Port", "Mode", "Orders", "Rev (Cr)", "Transit (d)", "Excep %"],
        colWidths=[0.32, 0.16, 0.11, 0.13, 0.14, 0.14],
        loc="center",
        cellLoc="center",
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(8.4)
    tbl.scale(1.0, 1.48)
    for col_idx in range(len(cols)):
        tbl[(0, col_idx)].set_facecolor("#1E293B")
        tbl[(0, col_idx)].set_text_props(color="white", fontweight="bold")

    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png


def main() -> int:
    """Run W6D4 Vanna + Superset Executive Reporting pipeline & end-to-end tests."""
    logger = configure_logging()
    logger.info("Starting W6D4 Vanna + Superset Executive Reporting verification.")

    ensure_exec_databases(DEFAULT_DB_PATH, DEFAULT_PG_SEED_PATH, force_rebuild=True)
    vn = create_exec_trained_vanna(db_path=DEFAULT_DB_PATH, reset_store=True)
    training_df = vn.get_training_data()
    logger.info(
        "Vanna connected to '%s' and trained on %d total items (%d Q&A pairs).",
        DEFAULT_DB_PATH,
        len(training_df),
        len(TRAINING_QA_PAIRS),
    )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    SUPERSET_CSV_DIR.mkdir(parents=True, exist_ok=True)

    txt_lines: list[str] = [
        "W6D4: Vanna + Superset Executive Reporting — 10 Query Outputs & Verification",
        f"Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 78,
        "",
    ]
    md_rows: list[dict[str, Any]] = []
    passed_count = 0

    for spec in TEST_EXEC_NL_QUERIES:
        qid = spec["id"]
        question = spec["question"]
        gen_sql = validate_read_only_sql(vn.generate_sql(question=question, allow_llm_to_see_data=False))
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])
        chart_type, takeaway = recommend_superset_chart(question, df_actual)

        df_actual.to_csv(SUPERSET_CSV_DIR / f"{qid.lower().replace('-', '_')}.csv", index=False, encoding="utf-8")

        is_match = frames_match(df_actual, df_expected)
        status = "PASS" if is_match else "FAIL"
        if is_match:
            passed_count += 1

        md_rows.append(
            {
                "Query ID": qid,
                "Natural Language Query": question,
                "Superset Chart": chart_type,
                "Rows": len(df_actual),
                "Manual SQL Match": status,
            }
        )
        txt_lines.extend(
            [
                f"### {qid}: {question}",
                f"Superset Chart: {chart_type} | Mode: {vn.last_generation_mode} | Verification: {status}",
                f"Executive Takeaway: {takeaway}",
                f"Generated SQL: {gen_sql}",
                df_actual.to_string(index=False),
                "-" * 78,
            ]
        )

    client = TestClient(app)
    health_resp = client.get("/health")
    analyst_resp = client.post(
        "/cia/sql-analyst",
        json={"question": TEST_EXEC_NL_QUERIES[0]["question"], "execute": True, "max_rows": 10},
    )
    briefing_resp = client.post("/cia/executive-briefing")

    render_executive_briefing_png(briefing_resp.json(), EXEC_DASHBOARD_PNG)
    logger.info(
        "CIA Endpoints: /health -> %d | /cia/sql-analyst -> %d | /cia/executive-briefing -> %d (%d panels).",
        health_resp.status_code,
        analyst_resp.status_code,
        briefing_resp.status_code,
        briefing_resp.json().get("panel_count", 0),
    )

    QUERY_RESULTS_TXT.write_text("\n".join(txt_lines), encoding="utf-8")

    summary_df = pd.DataFrame(md_rows)
    qa_train_md = "\n".join(
        f"{idx}. **{p['question']}**\n   ```sql\n   {p['sql']}\n   ```"
        for idx, p in enumerate(TRAINING_QA_PAIRS, start=1)
    )
    analyst_json = analyst_resp.json()
    report_md = "\n".join(
        [
            "# W6D4: Combining Vanna + Superset for Executive Reporting — Verification Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Database: `data/tradesight_exec.db` (`1,250` orders)*",
            "",
            "## 1. 5 Executive Q&A Pairs Trained in Vanna",
            qa_train_md,
            "",
            f"## 2. 10 Executive NL Queries Verified (`{passed_count}/10` PASS)",
            "",
            str(summary_df.to_markdown(index=False)),
            "",
            "## 3. CIA Endpoints & Superset Briefing Verification",
            f"- `GET /health` HTTP `{health_resp.status_code}`: `{health_resp.json()}`",
            f"- `POST /cia/sql-analyst` HTTP `{analyst_resp.status_code}` | Chart: `{analyst_json.get('superset_chart_type')}` | Rows: `{analyst_json.get('row_count')}` | Takeaway: `{analyst_json.get('executive_takeaway')}`",
            f"- `POST /cia/executive-briefing` HTTP `{briefing_resp.status_code}` -> Rendered `results/{EXEC_DASHBOARD_PNG.name}`",
            "",
        ]
    )
    VERIFICATION_REPORT_MD.write_text(report_md, encoding="utf-8")
    logger.info("W6D4 verification complete: %d/10 executive NL queries matched manual SQL.", passed_count)
    return 0 if passed_count == len(TEST_EXEC_NL_QUERIES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
