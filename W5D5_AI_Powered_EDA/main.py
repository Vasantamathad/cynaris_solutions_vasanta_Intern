"""
W5D5: Week 5 Capstone Project — AI-Powered EDA on an Indian Business Dataset

Unifies the Week 5 analytics stack on the Indian B2B Export dataset:
1. DuckDB + Polars (W5D3/W5D4): Joins orders, customer profiles, and product
   catalogue into an enriched dataset and engineers logistics/margin features.
2. Automated Visual EDA (W5D2): Generates a SweetViz interactive HTML profile
   and 4 executive Matplotlib/Seaborn charts.
3. AI-Powered Natural Language EDA (W5D1): Answers 5 Indian business questions
   with verified DuckDB/Polars analytics and optional LLM executive synthesis.
"""

from __future__ import annotations

import logging
import os
import sys
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import matplotlib

# Use non-interactive backend so chart generation works cleanly in headless runs.
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl
import seaborn as sns
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent

ORDERS_CSV = REPO_ROOT / "da_b2b_orders.csv"
CUSTOMERS_CSV = REPO_ROOT / "da_customer_profiles.csv"
PRODUCTS_CSV = REPO_ROOT / "da_product_catalogue.csv"

DATA_DIR = BASE_DIR / "data"
ENRICHED_CSV = DATA_DIR / "indian_b2b_export_enriched.csv"

RESULTS_DIR = BASE_DIR / "results"
CHARTS_DIR = RESULTS_DIR / "charts"
QUALITY_PROFILE_CSV = RESULTS_DIR / "data_quality_profile.csv"
SWEETVIZ_HTML = RESULTS_DIR / "sweetviz_indian_b2b_report.html"
AI_QA_MD = RESULTS_DIR / "ai_eda_qa_summary.md"
EXECUTIVE_REPORT_MD = RESULTS_DIR / "ai_eda_executive_report.md"

LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "ai_eda_log.txt"


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w5d5_ai_eda")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def load_environment(logger: logging.Logger) -> None:
    """Load optional .env configuration without logging secret values."""
    for env_path in (BASE_DIR / ".env", REPO_ROOT / "W5D1_PandasAI" / ".env", REPO_ROOT / ".env"):
        if env_path.exists():
            load_dotenv(env_path, override=False)
            logger.info("Loaded environment variables from '%s'.", env_path.name)
            return
    logger.info("No .env file detected; continuing with deterministic AI-EDA synthesis.")


def build_enriched_dataset(
    orders_path: Path = ORDERS_CSV,
    customers_path: Path = CUSTOMERS_CSV,
    products_path: Path = PRODUCTS_CSV,
    output_csv: Path = ENRICHED_CSV,
    logger: logging.Logger | None = None,
) -> pl.DataFrame:
    """Join B2B orders, customer profiles, and products via DuckDB and enrich with Polars."""
    for src in (orders_path, customers_path, products_path):
        if not src.exists():
            raise FileNotFoundError(f"Required source dataset not found: {src}")

    output_csv.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(database=":memory:")
    try:
        join_sql = f"""
            SELECT
                o.*,
                EXTRACT(YEAR FROM TRY_CAST(o.order_date AS DATE))::INTEGER AS order_year,
                EXTRACT(MONTH FROM TRY_CAST(o.order_date AS DATE))::INTEGER AS order_month,
                DATE_DIFF(
                    'day',
                    TRY_CAST(o.target_delivery_date AS DATE),
                    TRY_CAST(o.actual_delivery_date AS DATE)
                )::INTEGER AS delivery_delay_days,
                c.company_name,
                c.region AS customer_region,
                c.client_tier,
                c.payment_terms,
                c.credit_limit_usd,
                c.reliability_score_pct,
                c.onboarding_date,
                p.product_name,
                p.category AS product_category,
                p.hs_code,
                p.unit_cost_inr,
                p.base_price_usd,
                p.export_incentive_rate,
                p.requires_special_license,
                p.unit_weight_kg
            FROM read_csv_auto('{orders_path.as_posix()}') AS o
            LEFT JOIN read_csv_auto('{customers_path.as_posix()}') AS c
                ON o.customer_id = c.customer_id
            LEFT JOIN read_csv_auto('{products_path.as_posix()}') AS p
                ON o.product_id = p.product_id
        """
        con.execute(
            f"COPY ({join_sql}) TO '{output_csv.as_posix()}' (HEADER, DELIMITER ',');"
        )
    finally:
        con.close()

    df_pl = pl.read_csv(output_csv)

    # Engineer freight unit economics and SLA/compliance flags using Polars expressions.
    df_enriched = df_pl.with_columns(
        (pl.col("order_quantity") * pl.col("unit_weight_kg")).round(2).alias("total_weight_kg"),
        pl.when(pl.col("order_value_inr_realized") > 0)
        .then((pl.col("shipping_cost_inr") / pl.col("order_value_inr_realized") * 100.0).round(2))
        .otherwise(0.0)
        .alias("shipping_cost_pct"),
        (pl.col("shipment_status") != "Delivered On-Time").cast(pl.Int8).alias("is_late_or_delayed"),
        (pl.col("compliance_status") != "Compliant").cast(pl.Int8).alias("is_compliance_exception"),
    )

    df_enriched.write_csv(output_csv)
    if logger:
        logger.info(
            "Built enriched dataset '%s' with %d rows and %d columns.",
            output_csv,
            df_enriched.height,
            df_enriched.width,
        )
    return df_enriched


def profile_data_quality(df: pl.DataFrame, output_csv: Path = QUALITY_PROFILE_CSV) -> pd.DataFrame:
    """Compute column-level nulls, distinct counts, and data types."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    total_rows = df.height
    for col_name in df.columns:
        null_count = int(df[col_name].null_count())
        unique_count = int(df[col_name].n_unique())
        records.append(
            {
                "column_name": col_name,
                "dtype": str(df[col_name].dtype),
                "null_count": null_count,
                "null_pct": round((null_count / total_rows) * 100.0, 2) if total_rows else 0.0,
                "unique_count": unique_count,
            }
        )
    profile_df = pd.DataFrame(records)
    profile_df.to_csv(output_csv, index=False, encoding="utf-8")
    return profile_df


def run_sweetviz_eda(
    df_pd: pd.DataFrame,
    output_html: Path = SWEETVIZ_HTML,
    logger: logging.Logger | None = None,
) -> str:
    """Generate a SweetViz interactive HTML EDA report with NumPy 2.x compatibility shim."""
    output_html.parent.mkdir(parents=True, exist_ok=True)
    try:
        # SweetViz <= 2.3.1 references np.VisibleDeprecationWarning removed in NumPy 2.0.
        if not hasattr(np, "VisibleDeprecationWarning"):
            np.VisibleDeprecationWarning = DeprecationWarning  # type: ignore[attr-defined]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import sweetviz as sv

            report = sv.analyze(df_pd, pairwise_analysis="off")
            report.show_html(filepath=str(output_html), open_browser=False, layout="widescreen")

        status = f"Generated cleanly at `{output_html.relative_to(BASE_DIR).as_posix()}`"
        if logger:
            logger.info("SweetViz HTML report saved to '%s'.", output_html)
        return status
    except Exception as exc:  # pragma: no cover - environment-dependent visual dependency
        status = f"Skipped due to environment compatibility ({type(exc).__name__}: {exc})"
        if logger:
            logger.warning("SweetViz generation skipped: %s", exc)
        return status


def generate_executive_charts(
    df_pd: pd.DataFrame,
    charts_dir: Path = CHARTS_DIR,
    logger: logging.Logger | None = None,
) -> list[Path]:
    """Create 4 business EDA charts saved as high-DPI PNG files."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", context="notebook")
    created_files: list[Path] = []

    # 1. Revenue & Average Profit Margin by Product Category
    cat_summary = (
        df_pd.groupby("product_category", as_index=False)
        .agg(
            revenue_cr=("order_value_inr_realized", lambda s: s.sum() / 1e7),
            avg_margin_pct=("profit_margin_pct", "mean"),
        )
        .sort_values("revenue_cr", ascending=False)
    )
    fig, ax1 = plt.subplots(figsize=(9, 5))
    sns.barplot(data=cat_summary, x="product_category", y="revenue_cr", color="#2563EB", ax=ax1)
    ax1.set_title("Indian B2B Exports: Realized Revenue (INR Cr) & Avg Margin % by Category", fontsize=12, fontweight="bold")
    ax1.set_xlabel("Product Category")
    ax1.set_ylabel("Realized Revenue (INR Crores)", color="#1E3A8A")
    ax2 = ax1.twinx()
    ax2.plot(
        range(len(cat_summary)),
        cat_summary["avg_margin_pct"],
        color="#DC2626",
        marker="o",
        linewidth=2.2,
        label="Avg Profit Margin %",
    )
    ax2.set_ylabel("Average Profit Margin (%)", color="#991B1B")
    ax2.set_ylim(0, max(cat_summary["avg_margin_pct"].max() * 1.25, 10))
    plt.tight_layout()
    chart1 = charts_dir / "01_revenue_profit_by_category.png"
    fig.savefig(chart1, dpi=150)
    plt.close(fig)
    created_files.append(chart1)

    # 2. Net FX Gain/Loss in INR Lakhs by Settlement Currency
    fx_summary = (
        df_pd.groupby("settlement_currency", as_index=False)
        .agg(fx_lakhs=("fx_gain_loss_inr", lambda s: s.sum() / 1e5))
        .sort_values("fx_lakhs", ascending=True)
    )
    colors = ["#DC2626" if val < 0 else "#16A34A" for val in fx_summary["fx_lakhs"]]
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.barh(fx_summary["settlement_currency"], fx_summary["fx_lakhs"], color=colors)
    ax.axvline(0, color="#374151", linewidth=1)
    ax.set_title("FX Realization Impact (INR Lakhs) by Settlement Currency", fontsize=12, fontweight="bold")
    ax.set_xlabel("Net FX Gain / Loss (INR Lakhs)")
    ax.set_ylabel("Settlement Currency")
    plt.tight_layout()
    chart2 = charts_dir / "02_fx_gain_loss_by_currency.png"
    fig.savefig(chart2, dpi=150)
    plt.close(fig)
    created_files.append(chart2)

    # 3. Shipment Status Breakdown by Indian Origin Port
    port_status = pd.crosstab(df_pd["origin_port"], df_pd["shipment_status"], normalize="index") * 100.0
    fig, ax = plt.subplots(figsize=(9, 5))
    port_status.plot(kind="bar", stacked=True, colormap="Set2", ax=ax)
    ax.set_title("Delivery Reliability Breakdown (%) Across Indian Origin Ports", fontsize=12, fontweight="bold")
    ax.set_xlabel("Indian Origin Port")
    ax.set_ylabel("Share of Orders (%)")
    ax.legend(title="Shipment Status", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.xticks(rotation=15, ha="right")
    plt.tight_layout()
    chart3 = charts_dir / "03_delivery_compliance_by_port.png"
    fig.savefig(chart3, dpi=150)
    plt.close(fig)
    created_files.append(chart3)

    # 4. Gross Profit Heatmap: Customer Region vs Client Tier (INR Lakhs)
    tier_region = (
        df_pd.pivot_table(
            index="customer_region",
            columns="client_tier",
            values="gross_profit_inr",
            aggfunc=lambda s: s.sum() / 1e5,
            fill_value=0.0,
        )
    )
    fig, ax = plt.subplots(figsize=(9, 5))
    sns.heatmap(tier_region, annot=True, fmt=".1f", cmap="YlGnBu", linewidths=0.5, ax=ax)
    ax.set_title("Gross Profit Heatmap (INR Lakhs): Customer Region x Client Tier", fontsize=12, fontweight="bold")
    ax.set_xlabel("Client Tier")
    ax.set_ylabel("Customer Region")
    plt.tight_layout()
    chart4 = charts_dir / "04_client_tier_region_heatmap.png"
    fig.savefig(chart4, dpi=150)
    plt.close(fig)
    created_files.append(chart4)

    if logger:
        logger.info("Generated %d visual EDA charts in '%s'.", len(created_files), charts_dir)
    return created_files


def run_ai_eda_questions(df_pd: pd.DataFrame, logger: logging.Logger | None = None) -> list[dict[str, Any]]:
    """Run 5 Indian business NL questions backed by DuckDB analytical verification."""
    con = duckdb.connect(database=":memory:")
    con.register("b2b_exports", df_pd)

    specs: list[tuple[str, str]] = [
        (
            "Q1: Which product category generates the highest realized revenue (INR) and highest average profit margin (%)?",
            """
            SELECT
                product_category,
                COUNT(*) AS orders,
                ROUND(SUM(order_value_inr_realized) / 1e7, 2) AS revenue_inr_cr,
                ROUND(SUM(gross_profit_inr) / 1e5, 2) AS gross_profit_inr_lakhs,
                ROUND(AVG(profit_margin_pct), 2) AS avg_margin_pct
            FROM b2b_exports
            GROUP BY product_category
            ORDER BY revenue_inr_cr DESC
            """,
        ),
        (
            "Q2: How much net FX gain/loss (INR) occurred across settlement currencies, and which currency caused the largest loss?",
            """
            SELECT
                settlement_currency,
                COUNT(*) AS orders,
                ROUND(SUM(fx_gain_loss_inr) / 1e5, 2) AS net_fx_inr_lakhs,
                ROUND(AVG(fx_gain_loss_inr), 2) AS avg_fx_per_order_inr
            FROM b2b_exports
            GROUP BY settlement_currency
            ORDER BY net_fx_inr_lakhs ASC
            """,
        ),
        (
            "Q3: What are the late-delivery and compliance exception rates across Indian origin ports?",
            """
            SELECT
                origin_port,
                COUNT(*) AS total_orders,
                ROUND(AVG(is_late_or_delayed) * 100.0, 2) AS late_or_hold_pct,
                ROUND(AVG(is_compliance_exception) * 100.0, 2) AS compliance_exception_pct,
                ROUND(AVG(transit_days), 2) AS avg_transit_days
            FROM b2b_exports
            GROUP BY origin_port
            ORDER BY total_orders DESC
            """,
        ),
        (
            "Q4: Which top 5 destination countries and client tiers drive the highest gross profit (INR)?",
            """
            SELECT
                destination_country,
                client_tier,
                COUNT(*) AS orders,
                ROUND(SUM(gross_profit_inr) / 1e5, 2) AS gross_profit_inr_lakhs,
                ROUND(AVG(profit_margin_pct), 2) AS avg_margin_pct
            FROM b2b_exports
            GROUP BY destination_country, client_tier
            ORDER BY gross_profit_inr_lakhs DESC
            LIMIT 5
            """,
        ),
        (
            "Q5: How do Sea Freight and Air Cargo compare on transit days, shipping cost %, and profit margin %?",
            """
            SELECT
                shipping_mode,
                COUNT(*) AS orders,
                ROUND(AVG(transit_days), 2) AS avg_transit_days,
                ROUND(AVG(shipping_cost_pct), 2) AS avg_shipping_cost_pct,
                ROUND(AVG(profit_margin_pct), 2) AS avg_margin_pct,
                ROUND(SUM(gross_profit_inr) / 1e5, 2) AS gross_profit_inr_lakhs
            FROM b2b_exports
            GROUP BY shipping_mode
            ORDER BY orders DESC
            """,
        ),
    ]

    qa_results: list[dict[str, Any]] = []
    try:
        for question, sql in specs:
            res_df = con.execute(sql).fetchdf()
            qa_results.append(
                {
                    "question": question,
                    "sql": sql.strip(),
                    "table": res_df,
                }
            )
    finally:
        con.close()

    if logger:
        logger.info("Executed and verified %d AI-EDA business questions.", len(qa_results))
    return qa_results


def synthesize_ai_narrative(
    df_pd: pd.DataFrame,
    qa_results: list[dict[str, Any]],
    logger: logging.Logger | None = None,
) -> tuple[str, str]:
    """Generate an executive AI narrative via OpenAI if configured, else deterministic synthesis."""
    total_orders = len(df_pd)
    total_rev_cr = df_pd["order_value_inr_realized"].sum() / 1e7
    total_profit_cr = df_pd["gross_profit_inr"].sum() / 1e7
    net_fx_lakhs = df_pd["fx_gain_loss_inr"].sum() / 1e5
    avg_margin = df_pd["profit_margin_pct"].mean()
    late_rate = df_pd["is_late_or_delayed"].mean() * 100.0
    exception_rate = df_pd["is_compliance_exception"].mean() * 100.0

    q1_top = qa_results[0]["table"].iloc[0]
    q1_best_margin = qa_results[0]["table"].sort_values("avg_margin_pct", ascending=False).iloc[0]
    q2_worst_fx = qa_results[1]["table"].iloc[0]
    q2_best_fx = qa_results[1]["table"].iloc[-1]
    q3_worst_port = qa_results[2]["table"].sort_values("late_or_hold_pct", ascending=False).iloc[0]
    q4_top_segment = qa_results[3]["table"].iloc[0]
    q5_modes = {row["shipping_mode"]: row for _, row in qa_results[4]["table"].iterrows()}

    deterministic_brief = "\n".join(
        [
            f"- **Portfolio Scale:** Across `{total_orders:,}` Indian B2B export orders, realized revenue reached `INR {total_rev_cr:.2f} Cr` with `INR {total_profit_cr:.2f} Cr` gross profit (`{avg_margin:.2f}%` average margin).",
            f"- **Category Leadership vs Margin:** `{q1_top['product_category']}` led total revenue (`INR {q1_top['revenue_inr_cr']:.2f} Cr`), whereas `{q1_best_margin['product_category']}` achieved the highest average margin (`{q1_best_margin['avg_margin_pct']:.2f}%`).",
            f"- **FX Risk Exposure:** Portfolio net FX variance stood at `INR {net_fx_lakhs:.2f} Lakhs`. `{q2_worst_fx['settlement_currency']}` recorded the largest drag (`INR {q2_worst_fx['net_fx_inr_lakhs']:.2f} Lakhs`), while `{q2_best_fx['settlement_currency']}` performed best (`INR {q2_best_fx['net_fx_inr_lakhs']:.2f} Lakhs`).",
            f"- **Port SLA & Compliance Bottlenecks:** `{late_rate:.2f}%` of shipments missed on-time delivery and `{exception_rate:.2f}%` triggered compliance exceptions; `{q3_worst_port['origin_port']}` showed the highest delay/hold share (`{q3_worst_port['late_or_hold_pct']:.2f}%`).",
            f"- **Top Profit Pocket & Freight Trade-off:** `{q4_top_segment['destination_country']}` ({q4_top_segment['client_tier']}) led gross profit (`INR {q4_top_segment['gross_profit_inr_lakhs']:.2f} Lakhs`). Air Cargo cut average transit to `{q5_modes['Air Cargo']['avg_transit_days']:.2f}` days vs `{q5_modes['Sea Freight']['avg_transit_days']:.2f}` days for Sea Freight, at higher freight cost (`{q5_modes['Air Cargo']['avg_shipping_cost_pct']:.2f}%` vs `{q5_modes['Sea Freight']['avg_shipping_cost_pct']:.2f}%` of realized value).",
            "- **Actionable Recommendations:** (1) Hedge receivables in negative-FX currencies (`" + str(q2_worst_fx["settlement_currency"]) + "`) using forward contracts; (2) Audit pre-dispatch customs documentation at `" + str(q3_worst_port["origin_port"]) + "` to reduce hold delays; (3) Restrict Air Cargo to high-margin or urgent SLA orders where freight cost % stays below margin cushion.",
        ]
    )

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if api_key and not api_key.startswith("your-"):
        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, timeout=20.0)
            prompt = (
                "You are a senior Indian B2B export analytics advisor. Summarize these verified KPIs "
                "into 4 concise, boardroom-ready bullet points with exact numbers and 2 concrete actions:\n\n"
                + deterministic_brief
            )
            resp = client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=380,
            )
            llm_text = (resp.choices[0].message.content or "").strip()
            if llm_text:
                if logger:
                    logger.info("Generated AI Executive Narrative via OpenAI API.")
                return "LLM-Assisted (`OpenAI`) + Verified DuckDB/Polars Metrics", llm_text
        except Exception as exc:  # pragma: no cover - network/quota fallback
            if logger:
                logger.warning("OpenAI synthesis unavailable (%s); using deterministic AI narrative.", exc)

    return "Deterministic Analytical Engine (Offline-Safe Fallback)", deterministic_brief


def export_reports(
    df_pd: pd.DataFrame,
    profile_df: pd.DataFrame,
    qa_results: list[dict[str, Any]],
    narrative_mode: str,
    narrative_text: str,
    sweetviz_status: str,
    chart_paths: list[Path],
    logger: logging.Logger | None = None,
) -> None:
    """Write the AI Q&A summary and full Week 5 Capstone Executive Report."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    null_cols = int((profile_df["null_count"] > 0).sum())
    dup_orders = int(df_pd["order_id"].duplicated().sum())

    qa_sections: list[str] = [
        "# W5D5: AI-Powered Natural Language EDA — Q&A Summary",
        "",
        f"*Generated At: {ts} | Dataset: `{len(df_pd):,}` rows x `{df_pd.shape[1]}` columns | Narrative Mode: {narrative_mode}*",
        "",
    ]
    for item in qa_results:
        qa_sections.extend(
            [
                f"## {item['question']}",
                "",
                item["table"].to_markdown(index=False),
                "",
            ]
        )
    qa_sections.extend(["## AI Executive Narrative & Recommendations", "", narrative_text, ""])
    AI_QA_MD.write_text("\n".join(qa_sections), encoding="utf-8")

    chart_bullets = "\n".join(f"- `results/charts/{p.name}`" for p in chart_paths)
    exec_md = "\n".join(
        [
            "# W5D5: Week 5 Capstone Report — AI-Powered EDA on Indian B2B Export Dataset",
            "",
            f"*Generated At: {ts} | Enriched Dataset: `data/indian_b2b_export_enriched.csv` (`{len(df_pd):,}` rows, `{df_pd.shape[1]}` columns)*",
            "",
            "## 1. Architecture & Week 5 Stack Integration",
            "| Stage | Tooling | Role in Pipeline |",
            "|---|---|---|",
            "| Data Join & Feature Engineering | **DuckDB + Polars** | Joined `da_b2b_orders.csv`, `da_customer_profiles.csv`, and `da_product_catalogue.csv`; engineered `delivery_delay_days`, `total_weight_kg`, `shipping_cost_pct`, and SLA/compliance flags. |",
            f"| Automated Visual EDA | **SweetViz + Matplotlib/Seaborn** | SweetViz status: {sweetviz_status}; exported 4 business charts under `results/charts/`. |",
            f"| AI-Powered NL Q&A | **DuckDB Verification + {narrative_mode}** | Answered 5 executive business questions with verified tables and synthesized strategic recommendations. |",
            "",
            "## 2. Data Quality Audit Summary",
            f"- **Total Rows:** `{len(df_pd):,}` | **Total Columns:** `{df_pd.shape[1]}`",
            f"- **Duplicate `order_id` Count:** `{dup_orders}`",
            f"- **Columns Containing Nulls:** `{null_cols}` (see `results/data_quality_profile.csv`)",
            "",
            "## 3. Top Executive Insights & Recommendations",
            narrative_text,
            "",
            "## 4. Analytical Query Results (Q1–Q5)",
            *(
                line
                for item in qa_results
                for line in (f"### {item['question']}", "", item["table"].to_markdown(index=False), "")
            ),
            "## 5. Generated Visual Artifacts",
            chart_bullets,
            "",
        ]
    )
    EXECUTIVE_REPORT_MD.write_text(exec_md, encoding="utf-8")

    if logger:
        logger.info("Exported AI Q&A summary to '%s' and executive report to '%s'.", AI_QA_MD, EXECUTIVE_REPORT_MD)


def main() -> int:
    """Run the complete W5D5 AI-Powered EDA capstone pipeline."""
    logger = configure_logging(LOG_FILE)
    logger.info("Starting W5D5 AI-Powered EDA pipeline on Indian B2B Export dataset.")

    try:
        load_environment(logger)
        df_enriched_pl = build_enriched_dataset(logger=logger)
        profile_df = profile_data_quality(df_enriched_pl, QUALITY_PROFILE_CSV)

        df_pd = pd.DataFrame(df_enriched_pl.to_dicts())
        sweetviz_status = run_sweetviz_eda(df_pd, SWEETVIZ_HTML, logger=logger)
        chart_paths = generate_executive_charts(df_pd, CHARTS_DIR, logger=logger)
        qa_results = run_ai_eda_questions(df_pd, logger=logger)
        narrative_mode, narrative_text = synthesize_ai_narrative(df_pd, qa_results, logger=logger)

        export_reports(
            df_pd=df_pd,
            profile_df=profile_df,
            qa_results=qa_results,
            narrative_mode=narrative_mode,
            narrative_text=narrative_text,
            sweetviz_status=sweetviz_status,
            chart_paths=chart_paths,
            logger=logger,
        )
        logger.info("W5D5 AI-Powered EDA pipeline completed successfully.")
        return 0
    except Exception as exc:
        logger.error("W5D5 pipeline failed: %s", exc, exc_info=True)
        print(f"\n[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
