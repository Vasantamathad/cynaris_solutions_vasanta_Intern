"""
W6D5: Week 6 Project — NL SQL Dashboard on CRM Data Verification Runner

1. Builds `data/indian_crm.db` (`15` reps, `200` accounts, `1,500` deals, `3,000` activities)
   and `data/init_postgres_crm.sql`.
2. Trains `IndianCRMVanna` on 5 DDLs/views, 4 CRM business rules, and 5 CRM Q&A pairs.
3. Executes 10 natural language CRM queries and verifies 10/10 SQL parity against
   manually authored SQLite reference queries.
4. Exports CRM dataset CSVs (`results/crm_datasets/*.csv`) and renders a 5-chart
   CRM Dashboard PNG (`results/crm_nl_sql_dashboard.png`).
5. Tests FastAPI `/health`, `/dashboard`, `/cia/crm-overview`, and `POST /cia/sql-analyst`
   end-to-end via `TestClient(app)`.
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
from crm_db_setup import DEFAULT_DB_PATH, DEFAULT_PG_SEED_PATH, ensure_crm_databases
from vanna_crm import (
    TRAINING_QA_PAIRS,
    create_crm_trained_vanna,
    recommend_crm_chart,
    validate_read_only_sql,
)

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
CRM_CSV_DIR = RESULTS_DIR / "crm_datasets"
QUERY_RESULTS_TXT = RESULTS_DIR / "nl_query_10_crm_results.txt"
VERIFICATION_REPORT_MD = RESULTS_DIR / "crm_sql_verification_report.md"
CRM_DASHBOARD_PNG = RESULTS_DIR / "crm_nl_sql_dashboard.png"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "w6d5_crm_log.txt"

TEST_CRM_NL_QUERIES: list[dict[str, str]] = [
    {
        "id": "NL-01",
        "question": "Compare industry won revenue in Cr and win rate % ordered descending.",
        "expected_sql": (
            "SELECT a.industry, COUNT(d.deal_id) AS total_deals, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN 100.0 ELSE 0.0 END) / "
            "NULLIF(SUM(CASE WHEN d.stage IN ('Closed Won', 'Closed Lost') THEN 1.0 ELSE 0.0 END), 0) AS NUMERIC), 2) AS win_rate_pct "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "GROUP BY a.industry "
            "ORDER BY won_revenue_inr_cr DESC;"
        ),
    },
    {
        "id": "NL-02",
        "question": "Show deal count, average deal size in Lakhs, and average sales cycle days by customer segment.",
        "expected_sql": (
            "SELECT a.segment, COUNT(d.deal_id) AS deals, "
            "ROUND(CAST(AVG(d.deal_value_inr) / 100000.0 AS NUMERIC), 2) AS avg_deal_inr_lakhs, "
            "ROUND(CAST(AVG(d.sales_cycle_days) AS NUMERIC), 1) AS avg_sales_cycle_days "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "GROUP BY a.segment "
            "ORDER BY avg_deal_inr_lakhs DESC;"
        ),
    },
    {
        "id": "NL-03",
        "question": "Show closed lost deal count and lost revenue in Cr by loss reason.",
        "expected_sql": (
            "SELECT loss_reason, COUNT(*) AS lost_deals, "
            "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS lost_revenue_inr_cr "
            "FROM crm_deals "
            "WHERE stage = 'Closed Lost' "
            "GROUP BY loss_reason "
            "ORDER BY lost_revenue_inr_cr DESC;"
        ),
    },
    {
        "id": "NL-04",
        "question": "Show open pipeline and weighted pipeline in Cr by region.",
        "expected_sql": (
            "SELECT a.region, COUNT(d.deal_id) AS open_deals, "
            "ROUND(CAST(SUM(d.deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS open_pipeline_inr_cr, "
            "ROUND(CAST(SUM(d.deal_value_inr * d.win_probability_pct / 100.0) / 10000000.0 AS NUMERIC), 2) AS weighted_pipeline_inr_cr "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "WHERE d.stage NOT IN ('Closed Won', 'Closed Lost') "
            "GROUP BY a.region "
            "ORDER BY weighted_pipeline_inr_cr DESC;"
        ),
    },
    {
        "id": "NL-05",
        "question": "Identify the top 5 cities by closed-won revenue in INR crores.",
        "expected_sql": (
            "SELECT a.city, COUNT(d.deal_id) AS deals, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "GROUP BY a.city "
            "ORDER BY won_revenue_inr_cr DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-06",
        "question": "List the top 5 largest open deals currently in Negotiation stage.",
        "expected_sql": (
            "SELECT d.deal_id, a.account_name, r.rep_name, "
            "ROUND(CAST(d.deal_value_inr / 100000.0 AS NUMERIC), 2) AS deal_value_inr_lakhs, "
            "d.created_date "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "JOIN crm_reps AS r ON d.rep_id = r.rep_id "
            "WHERE d.stage = 'Negotiation' "
            "ORDER BY d.deal_value_inr DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-07",
        "question": "Summarize CRM activity count, completion rate %, and average duration by activity type.",
        "expected_sql": (
            "SELECT activity_type, COUNT(*) AS total_activities, "
            "ROUND(CAST(AVG(CASE WHEN outcome = 'Completed' THEN 100.0 ELSE 0.0 END) AS NUMERIC), 2) AS completion_rate_pct, "
            "ROUND(CAST(AVG(duration_mins) AS NUMERIC), 1) AS avg_duration_mins "
            "FROM crm_activities "
            "GROUP BY activity_type "
            "ORDER BY total_activities DESC;"
        ),
    },
    {
        "id": "NL-08",
        "question": "List the top 5 accounts by closed-won revenue in INR lakhs.",
        "expected_sql": (
            "SELECT a.account_name, a.industry, a.city, COUNT(d.deal_id) AS deals, "
            "ROUND(CAST(SUM(d.deal_value_inr) / 100000.0 AS NUMERIC), 2) AS total_value_inr_lakhs "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "WHERE d.stage = 'Closed Won' "
            "GROUP BY a.account_id, a.account_name, a.industry, a.city "
            "ORDER BY total_value_inr_lakhs DESC LIMIT 5;"
        ),
    },
    {
        "id": "NL-09",
        "question": "Show quarterly closed-won deal count and revenue in Cr ordered chronologically.",
        "expected_sql": (
            "SELECT SUBSTR(closed_date, 1, 4) || '-Q' || "
            "((CAST(SUBSTR(closed_date, 6, 2) AS INTEGER) - 1) / 3 + 1) AS closed_quarter, "
            "COUNT(*) AS won_deals, "
            "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr "
            "FROM crm_deals "
            "WHERE stage = 'Closed Won' AND closed_date IS NOT NULL "
            "GROUP BY closed_quarter "
            "ORDER BY closed_quarter ASC;"
        ),
    },
    {
        "id": "NL-10",
        "question": "Which top 5 sales reps logged the most completed activities?",
        "expected_sql": (
            "SELECT r.rep_name, r.region, COUNT(act.activity_id) AS completed_activities, "
            "ROUND(CAST(AVG(act.duration_mins) AS NUMERIC), 1) AS avg_call_mins "
            "FROM crm_reps AS r "
            "JOIN crm_activities AS act ON r.rep_id = act.rep_id "
            "WHERE act.outcome = 'Completed' "
            "GROUP BY r.rep_id, r.rep_name, r.region "
            "ORDER BY completed_activities DESC LIMIT 5;"
        ),
    },
]


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w6d5_crm")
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


def render_crm_dashboard_png(client: TestClient, out_png: Path = CRM_DASHBOARD_PNG) -> Path:
    """Render a 5-chart Indian CRM NL-SQL Dashboard PNG from live CIA endpoints."""
    sns.set_theme(style="whitegrid", context="notebook")
    out_png.parent.mkdir(parents=True, exist_ok=True)

    overview = client.get("/cia/crm-overview").json()
    kpis = overview["kpis"]
    df_stage = pd.DataFrame(overview["stages"])

    df_qtr = pd.DataFrame(
        client.post(
            "/cia/sql-analyst",
            json={"question": TEST_CRM_NL_QUERIES[8]["question"], "execute": True, "max_rows": 20},
        ).json()["rows"]
    )
    df_loss = pd.DataFrame(
        client.post(
            "/cia/sql-analyst",
            json={"question": TEST_CRM_NL_QUERIES[2]["question"], "execute": True, "max_rows": 10},
        ).json()["rows"]
    )
    df_reps = pd.DataFrame(
        client.post(
            "/cia/sql-analyst",
            json={"question": "Which top 5 sales reps achieved the highest quota attainment percentage?", "execute": True, "max_rows": 5},
        ).json()["rows"]
    )

    fig = plt.figure(figsize=(18, 11.5), facecolor="#F8FAFC")
    gs = gridspec.GridSpec(3, 2, height_ratios=[0.65, 1.35, 1.35], hspace=0.44, wspace=0.22)
    fig.suptitle(
        "W6D5: Indian B2B CRM Analytics — NL-to-SQL Dashboard (Vanna + CIA)",
        fontsize=17,
        fontweight="bold",
        color="#0F172A",
        y=0.97,
    )

    ax_kpi = fig.add_subplot(gs[0, :])
    ax_kpi.axis("off")
    cards = [
        ("TOTAL CRM DEALS", f"{int(kpis['total_deals']):,}", "15 Reps | 200 Accounts", "#1E293B", "#38BDF8"),
        ("OPEN PIPELINE", f"INR {float(kpis['open_pipeline_inr_cr']):.2f} Cr", "Active Funnel Value", "#1E293B", "#FACC15"),
        ("CLOSED-WON REVENUE", f"INR {float(kpis['closed_won_inr_cr']):.2f} Cr", f"Win Rate: {float(kpis['win_rate_pct']):.2f}%", "#1E293B", "#4ADE80"),
        ("AVG SALES CYCLE", f"{float(kpis['avg_sales_cycle_days']):.1f} Days", "Closed Opportunities", "#1E293B", "#C084FC"),
    ]
    for idx, (label, val, sub, bg, fg) in enumerate(cards):
        x0 = 0.01 + idx * 0.247
        ax_kpi.add_patch(Rectangle((x0, 0.06), 0.232, 0.88, facecolor=bg, edgecolor="#475569", linewidth=1.2))
        ax_kpi.text(x0 + 0.116, 0.74, label, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#CBD5E1")
        ax_kpi.text(x0 + 0.116, 0.46, val, ha="center", va="center", fontsize=17, fontweight="bold", color=fg)
        ax_kpi.text(x0 + 0.116, 0.18, sub, ha="center", va="center", fontsize=8.5, color="#E2E8F0")

    ax_bar = fig.add_subplot(gs[1, 0])
    sns.barplot(data=df_stage, x="stage", y="deal_value_inr_cr", palette="Blues_d", hue="stage", legend=False, ax=ax_bar)
    for idx, (_, row) in enumerate(df_stage.reset_index(drop=True).iterrows()):
        h = float(row["deal_value_inr_cr"])
        ax_bar.text(idx, h + 1.5, f"{h:.1f} Cr\n({int(row['deals'])})", ha="center", va="bottom", fontsize=8, fontweight="bold")
    ax_bar.set_ylim(0, float(df_stage["deal_value_inr_cr"].max()) * 1.24)
    ax_bar.set_title("1. FUNNEL BAR: CRM Value (INR Cr) & Deal Count by Stage", fontweight="bold")
    ax_bar.set_xlabel("")
    ax_bar.set_ylabel("Value (INR Cr)")
    ax_bar.tick_params(axis="x", rotation=12)

    ax_line = fig.add_subplot(gs[1, 1])
    ax_line.plot(df_qtr["closed_quarter"], df_qtr["won_revenue_inr_cr"], marker="o", linewidth=2.3, color="#16A34A", label="Closed-Won (Cr)")
    ax_line.fill_between(df_qtr["closed_quarter"], df_qtr["won_revenue_inr_cr"], alpha=0.12, color="#16A34A")
    ax_line.set_title("2. TREND LINE: Quarterly Closed-Won Revenue (INR Cr)", fontweight="bold")
    ax_line.set_ylabel("INR Crores")
    ax_line.legend(loc="upper left", fontsize=8.5)

    ax_pie = fig.add_subplot(gs[2, 0])
    ax_pie.pie(
        df_loss["lost_revenue_inr_cr"],
        labels=df_loss["loss_reason"],
        autopct="%1.1f%%",
        startangle=135,
        colors=sns.color_palette("Set2", len(df_loss)),
        textprops={"fontsize": 9.5, "fontweight": "bold"},
    )
    ax_pie.set_title("3. LOSS REASON PIE: Closed-Lost Revenue Share", fontweight="bold")

    ax_tbl = fig.add_subplot(gs[2, 1])
    ax_tbl.axis("off")
    ax_tbl.set_title("4. LEADERBOARD TABLE: Top 5 Sales Reps by Quota Attainment %", fontweight="bold", pad=8)
    cols = ["rep_name", "segment_pod", "region", "quota_inr_cr", "won_inr_cr", "quota_attainment_pct"]
    tbl = ax_tbl.table(
        cellText=df_reps[cols].astype(str).values.tolist(),
        colLabels=["Sales Rep", "Pod", "Region", "Quota (Cr)", "Won (Cr)", "Attain %"],
        colWidths=[0.26, 0.16, 0.12, 0.15, 0.15, 0.16],
        loc="center",
        cellLoc="center",
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(8.5)
    tbl.scale(1.0, 1.55)
    for col_idx in range(len(cols)):
        tbl[(0, col_idx)].set_facecolor("#1E293B")
        tbl[(0, col_idx)].set_text_props(color="white", fontweight="bold")

    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png


def main() -> int:
    """Run W6D5 CRM NL-to-SQL verification, CIA E2E tests, and dashboard PNG export."""
    logger = configure_logging()
    logger.info("Starting W6D5 Week 6 Project: NL SQL Dashboard on CRM Data.")

    ensure_crm_databases(DEFAULT_DB_PATH, DEFAULT_PG_SEED_PATH, force_rebuild=True)
    vn = create_crm_trained_vanna(db_path=DEFAULT_DB_PATH, reset_store=True)
    training_df = vn.get_training_data()
    logger.info(
        "Vanna connected to '%s' and trained on %d total items (%d Q&A pairs).",
        DEFAULT_DB_PATH,
        len(training_df),
        len(TRAINING_QA_PAIRS),
    )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CRM_CSV_DIR.mkdir(parents=True, exist_ok=True)

    txt_lines: list[str] = [
        "W6D5: Indian CRM NL-to-SQL Dashboard — 10 Query Outputs & Verification",
        f"Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 78,
        "",
    ]
    md_rows: list[dict[str, Any]] = []
    passed_count = 0

    for spec in TEST_CRM_NL_QUERIES:
        qid = spec["id"]
        question = spec["question"]
        gen_sql = validate_read_only_sql(vn.generate_sql(question=question, allow_llm_to_see_data=False))
        df_actual = vn.run_sql(gen_sql)
        df_expected = vn.run_sql(spec["expected_sql"])
        chart_type, takeaway = recommend_crm_chart(question, df_actual)

        df_actual.to_csv(CRM_CSV_DIR / f"{qid.lower().replace('-', '_')}.csv", index=False, encoding="utf-8")

        is_match = frames_match(df_actual, df_expected)
        status = "PASS" if is_match else "FAIL"
        if is_match:
            passed_count += 1

        md_rows.append(
            {
                "Query ID": qid,
                "Natural Language CRM Query": question,
                "Chart Type": chart_type,
                "Rows": len(df_actual),
                "Manual SQL Match": status,
            }
        )
        txt_lines.extend(
            [
                f"### {qid}: {question}",
                f"Chart: {chart_type} | Mode: {vn.last_generation_mode} | Verification: {status}",
                f"Takeaway: {takeaway}",
                f"Generated SQL: {gen_sql}",
                df_actual.to_string(index=False),
                "-" * 78,
            ]
        )

    client = TestClient(app)
    health_resp = client.get("/health")
    dash_resp = client.get("/dashboard")
    analyst_resp = client.post(
        "/cia/sql-analyst",
        json={"question": TEST_CRM_NL_QUERIES[0]["question"], "execute": True, "max_rows": 10},
    )
    render_crm_dashboard_png(client, CRM_DASHBOARD_PNG)

    logger.info(
        "CIA Endpoints: /health -> %d | /dashboard -> %d | POST /cia/sql-analyst -> %d (%d rows).",
        health_resp.status_code,
        dash_resp.status_code,
        analyst_resp.status_code,
        analyst_resp.json().get("row_count", 0),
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
            "# W6D5: Week 6 Project — NL SQL Dashboard on CRM Data Verification Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Database: `data/indian_crm.db` (`1,500` deals, `200` accounts, `15` reps, `3,000` activities)*",
            "",
            "## 1. 5 CRM Training Q&A Pairs Loaded into Vanna",
            qa_train_md,
            "",
            f"## 2. 10 CRM NL Queries Verified (`{passed_count}/10` PASS)",
            "",
            str(summary_df.to_markdown(index=False)),
            "",
            "## 3. CIA Endpoint & Interactive Dashboard Check",
            f"- `GET /health` HTTP `{health_resp.status_code}`: `{health_resp.json()}`",
            f"- `GET /dashboard` HTTP `{dash_resp.status_code}` (`text/html` interactive CRM NL-to-SQL dashboard)",
            f"- `POST /cia/sql-analyst` HTTP `{analyst_resp.status_code}` | Chart: `{analyst_json.get('recommended_chart')}` | Rows: `{analyst_json.get('row_count')}` | Takeaway: `{analyst_json.get('crm_takeaway')}`",
            f"- Dashboard PNG Exported: `results/{CRM_DASHBOARD_PNG.name}`",
            "",
        ]
    )
    VERIFICATION_REPORT_MD.write_text(report_md, encoding="utf-8")
    logger.info("W6D5 verification complete: %d/10 CRM NL queries matched manual SQL.", passed_count)
    return 0 if passed_count == len(TEST_CRM_NL_QUERIES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
