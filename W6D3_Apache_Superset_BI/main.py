from __future__ import annotations

import csv
import datetime
import logging
import sqlite3
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import pandas as pd
import seaborn as sns

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent

RAW_ORDERS = REPO_ROOT / "da_b2b_orders.csv"
RAW_CUSTOMERS = REPO_ROOT / "da_customer_profiles.csv"
RAW_PRODUCTS = REPO_ROOT / "da_product_catalogue.csv"

DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "tradesight.db"
POSTGRES_INIT_SQL = DATA_DIR / "init_postgres.sql"

SQL_DIR = BASE_DIR / "sql"
RESULTS_DIR = BASE_DIR / "results"
SQL_RESULTS_DIR = RESULTS_DIR / "sql_results"
DASHBOARD_V1_PNG = RESULTS_DIR / "tradesight_bi_dashboard_v1.png"
DASHBOARD_V2_PNG = RESULTS_DIR / "tradesight_bi_dashboard_v2_improved.png"
BI_SUMMARY_MD = RESULTS_DIR / "bi_sql_summary.md"

LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "w6d3_bi_log.txt"


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w6d3_superset_bi")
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


def _sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return str(val)
    return "'" + str(val).replace("'", "''") + "'"


def load_raw_records() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[tuple[Any, ...]]]:
    """Read and clean raw CSV packs from the repository root."""
    for src in (RAW_ORDERS, RAW_CUSTOMERS, RAW_PRODUCTS):
        if not src.exists():
            raise FileNotFoundError(f"Required raw CSV not found: {src}")

    with RAW_CUSTOMERS.open("r", encoding="utf-8-sig") as f:
        customers: list[dict[str, Any]] = [dict(row) for row in csv.DictReader(f)]
    with RAW_PRODUCTS.open("r", encoding="utf-8-sig") as f:
        products: list[dict[str, Any]] = [dict(row) for row in csv.DictReader(f)]
    with RAW_ORDERS.open("r", encoding="utf-8-sig") as f:
        orders: list[dict[str, Any]] = [dict(row) for row in csv.DictReader(f)]

    for c in customers:
        c["credit_limit_usd"] = float(c["credit_limit_usd"])
        c["reliability_score_pct"] = float(c["reliability_score_pct"])

    for p in products:
        p["unit_cost_inr"] = float(p["unit_cost_inr"])
        p["base_price_usd"] = float(p["base_price_usd"])
        p["export_incentive_rate"] = float(p["export_incentive_rate"])
        p["requires_special_license"] = 1 if str(p["requires_special_license"]).lower() in {"true", "1"} else 0
        p["unit_weight_kg"] = float(p["unit_weight_kg"])

    cleaned_orders: list[dict[str, Any]] = []
    for o in orders:
        rec: dict[str, Any] = dict(o)
        rec["order_quantity"] = int(rec["order_quantity"])
        rec["unit_price_foreign"] = float(rec["unit_price_foreign"])
        rec["order_value_foreign"] = float(rec["order_value_foreign"])
        rec["booking_fx_rate"] = float(rec["booking_fx_rate"])
        rec["settlement_fx_rate"] = float(rec["settlement_fx_rate"])
        rec["order_value_inr_booked"] = float(rec["order_value_inr_booked"])
        rec["order_value_inr_realized"] = float(rec["order_value_inr_realized"])
        rec["fx_gain_loss_inr"] = float(rec["fx_gain_loss_inr"])
        rec["cogs_inr"] = float(rec["cogs_inr"])
        rec["shipping_cost_inr"] = float(rec["shipping_cost_inr"])
        rec["customs_handling_inr"] = float(rec["customs_handling_inr"])
        rec["total_cost_inr"] = float(rec["total_cost_inr"])
        rec["gross_profit_inr"] = float(rec["gross_profit_inr"])
        rec["profit_margin_pct"] = float(rec["profit_margin_pct"])
        rec["compliance_delay_days"] = int(rec["compliance_delay_days"])

        actual_str = (rec.get("actual_delivery_date") or "").strip()
        if actual_str:
            rec["actual_delivery_date"] = actual_str
            rec["transit_days"] = int(rec["transit_days"])
        else:
            rec["actual_delivery_date"] = None
            rec["transit_days"] = None

        cleaned_orders.append(rec)

    countries = [
        ("United States", "USA", "North America", "USD", 83.50),
        ("United Kingdom", "GBR", "Europe", "GBP", 105.80),
        ("Germany", "DEU", "Europe", "EUR", 90.20),
        ("United Arab Emirates", "ARE", "Middle East", "AED", 22.75),
        ("Singapore", "SGP", "Asia-Pacific", "SGD", 62.10),
        ("Japan", "JPN", "Asia-Pacific", "JPY", 0.55),
        ("Australia", "AUS", "Asia-Pacific", "AUD", 54.60),
        ("Netherlands", "NLD", "Europe", "EUR", 90.20),
        ("Canada", "CAN", "North America", "CAD", 61.30),
        ("France", "FRA", "Europe", "EUR", 90.20),
        ("Saudi Arabia", "SAU", "Middle East", "SAR", 22.25),
        ("South Africa", "ZAF", "Africa", "ZAR", 4.50),
    ]
    return customers, products, cleaned_orders, countries


def build_sqlite_and_postgres_seed(
    db_path: Path = DB_PATH,
    pg_seed_path: Path = POSTGRES_INIT_SQL,
    logger: logging.Logger | None = None,
) -> Path:
    """Populate SQLite `tradesight.db` and export PostgreSQL Docker init script."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    customers, products, orders, countries = load_raw_records()

    ddl_sql = """
    CREATE TABLE IF NOT EXISTS dim_countries (
        country_name VARCHAR(100) PRIMARY KEY,
        country_code VARCHAR(10) NOT NULL,
        region VARCHAR(50) NOT NULL,
        default_currency VARCHAR(10) NOT NULL,
        base_fx_rate NUMERIC(10, 4) NOT NULL
    );

    CREATE TABLE IF NOT EXISTS dim_customers (
        customer_id VARCHAR(20) PRIMARY KEY,
        company_name VARCHAR(150) NOT NULL,
        country VARCHAR(100) NOT NULL,
        country_code VARCHAR(10) NOT NULL,
        region VARCHAR(50) NOT NULL,
        settlement_currency VARCHAR(10) NOT NULL,
        preferred_port VARCHAR(150) NOT NULL,
        client_tier VARCHAR(50) NOT NULL,
        payment_terms VARCHAR(50) NOT NULL,
        credit_limit_usd NUMERIC(12, 2) NOT NULL,
        reliability_score_pct NUMERIC(5, 2) NOT NULL,
        onboarding_date VARCHAR(20) NOT NULL
    );

    CREATE TABLE IF NOT EXISTS dim_products (
        product_id VARCHAR(20) PRIMARY KEY,
        product_name VARCHAR(150) NOT NULL,
        category VARCHAR(100) NOT NULL,
        hs_code VARCHAR(20) NOT NULL,
        unit_cost_inr NUMERIC(12, 2) NOT NULL,
        base_price_usd NUMERIC(12, 2) NOT NULL,
        export_incentive_rate NUMERIC(5, 4) NOT NULL,
        requires_special_license INTEGER NOT NULL,
        unit_weight_kg NUMERIC(8, 2) NOT NULL
    );

    CREATE TABLE IF NOT EXISTS fct_export_orders (
        order_id VARCHAR(25) PRIMARY KEY,
        order_date VARCHAR(20) NOT NULL,
        customer_id VARCHAR(20) NOT NULL,
        product_id VARCHAR(20) NOT NULL,
        order_quantity INTEGER NOT NULL,
        settlement_currency VARCHAR(10) NOT NULL,
        unit_price_foreign NUMERIC(12, 2) NOT NULL,
        order_value_foreign NUMERIC(14, 2) NOT NULL,
        booking_fx_rate NUMERIC(10, 4) NOT NULL,
        settlement_fx_rate NUMERIC(10, 4) NOT NULL,
        order_value_inr_booked NUMERIC(14, 2) NOT NULL,
        order_value_inr_realized NUMERIC(14, 2) NOT NULL,
        fx_gain_loss_inr NUMERIC(14, 2) NOT NULL,
        shipping_mode VARCHAR(30) NOT NULL,
        origin_port VARCHAR(100) NOT NULL,
        destination_country VARCHAR(100) NOT NULL,
        destination_port VARCHAR(150) NOT NULL,
        dispatch_date VARCHAR(20) NOT NULL,
        target_delivery_date VARCHAR(20) NOT NULL,
        actual_delivery_date VARCHAR(20),
        transit_days INTEGER,
        shipment_status VARCHAR(50) NOT NULL,
        compliance_status VARCHAR(50) NOT NULL,
        compliance_flag_type VARCHAR(100) NOT NULL,
        compliance_delay_days INTEGER NOT NULL,
        cogs_inr NUMERIC(14, 2) NOT NULL,
        shipping_cost_inr NUMERIC(14, 2) NOT NULL,
        customs_handling_inr NUMERIC(14, 2) NOT NULL,
        total_cost_inr NUMERIC(14, 2) NOT NULL,
        gross_profit_inr NUMERIC(14, 2) NOT NULL,
        profit_margin_pct NUMERIC(6, 2) NOT NULL
    );
    """.strip()

    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(ddl_sql)
        conn.executemany("INSERT INTO dim_countries VALUES (?, ?, ?, ?, ?);", countries)
        conn.executemany(
            """
            INSERT INTO dim_customers VALUES (
                :customer_id, :company_name, :country, :country_code, :region,
                :settlement_currency, :preferred_port, :client_tier, :payment_terms,
                :credit_limit_usd, :reliability_score_pct, :onboarding_date
            );
            """,
            customers,
        )
        conn.executemany(
            """
            INSERT INTO dim_products VALUES (
                :product_id, :product_name, :category, :hs_code, :unit_cost_inr,
                :base_price_usd, :export_incentive_rate, :requires_special_license,
                :unit_weight_kg
            );
            """,
            products,
        )
        conn.executemany(
            """
            INSERT INTO fct_export_orders VALUES (
                :order_id, :order_date, :customer_id, :product_id, :order_quantity,
                :settlement_currency, :unit_price_foreign, :order_value_foreign,
                :booking_fx_rate, :settlement_fx_rate, :order_value_inr_booked,
                :order_value_inr_realized, :fx_gain_loss_inr, :shipping_mode,
                :origin_port, :destination_country, :destination_port,
                :dispatch_date, :target_delivery_date, :actual_delivery_date,
                :transit_days, :shipment_status, :compliance_status,
                :compliance_flag_type, :compliance_delay_days, :cogs_inr,
                :shipping_cost_inr, :customs_handling_inr, :total_cost_inr,
                :gross_profit_inr, :profit_margin_pct
            );
            """,
            orders,
        )
        conn.commit()
    finally:
        conn.close()

    # Export clean PostgreSQL init script for Superset's `analytics_db` container.
    pg_lines = [
        "-- Auto-generated PostgreSQL initialization script for Superset W6D3",
        ddl_sql,
        "",
    ]
    for row in countries:
        vals = ", ".join(_sql_literal(v) for v in row)
        pg_lines.append(f"INSERT INTO dim_countries VALUES ({vals}) ON CONFLICT DO NOTHING;")

    cust_cols = (
        "customer_id", "company_name", "country", "country_code", "region",
        "settlement_currency", "preferred_port", "client_tier", "payment_terms",
        "credit_limit_usd", "reliability_score_pct", "onboarding_date",
    )
    for c in customers:
        vals = ", ".join(_sql_literal(c[k]) for k in cust_cols)
        pg_lines.append(f"INSERT INTO dim_customers VALUES ({vals}) ON CONFLICT DO NOTHING;")

    prod_cols = (
        "product_id", "product_name", "category", "hs_code", "unit_cost_inr",
        "base_price_usd", "export_incentive_rate", "requires_special_license", "unit_weight_kg",
    )
    for p in products:
        vals = ", ".join(_sql_literal(p[k]) for k in prod_cols)
        pg_lines.append(f"INSERT INTO dim_products VALUES ({vals}) ON CONFLICT DO NOTHING;")

    order_cols = (
        "order_id", "order_date", "customer_id", "product_id", "order_quantity",
        "settlement_currency", "unit_price_foreign", "order_value_foreign",
        "booking_fx_rate", "settlement_fx_rate", "order_value_inr_booked",
        "order_value_inr_realized", "fx_gain_loss_inr", "shipping_mode",
        "origin_port", "destination_country", "destination_port",
        "dispatch_date", "target_delivery_date", "actual_delivery_date",
        "transit_days", "shipment_status", "compliance_status",
        "compliance_flag_type", "compliance_delay_days", "cogs_inr",
        "shipping_cost_inr", "customs_handling_inr", "total_cost_inr",
        "gross_profit_inr", "profit_margin_pct",
    )
    for o in orders:
        vals = ", ".join(_sql_literal(o[k]) for k in order_cols)
        pg_lines.append(f"INSERT INTO fct_export_orders VALUES ({vals}) ON CONFLICT DO NOTHING;")

    pg_seed_path.parent.mkdir(parents=True, exist_ok=True)
    pg_seed_path.write_text("\n".join(pg_lines) + "\n", encoding="utf-8")

    if logger:
        logger.info("Built SQLite DB '%s' and PostgreSQL Docker seed '%s'.", db_path, pg_seed_path)
    return db_path


def run_bi_sql_queries(
    db_path: Path = DB_PATH,
    sql_dir: Path = SQL_DIR,
    out_dir: Path = SQL_RESULTS_DIR,
    logger: logging.Logger | None = None,
) -> dict[str, pd.DataFrame]:
    """Execute the 5 dashboard SQL queries and save each output CSV."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sql_files = sorted(sql_dir.glob("*.sql"))
    if len(sql_files) != 5:
        raise RuntimeError(f"Expected 5 dashboard SQL files in {sql_dir}, found {len(sql_files)}.")

    results: dict[str, pd.DataFrame] = {}
    conn = sqlite3.connect(db_path)
    try:
        for sql_file in sql_files:
            query_text = sql_file.read_text(encoding="utf-8")
            df = pd.read_sql_query(query_text, conn)
            results[sql_file.stem] = df
            df.to_csv(out_dir / f"{sql_file.stem}.csv", index=False, encoding="utf-8")
    finally:
        conn.close()

    if logger:
        logger.info("Executed %d Superset BI SQL queries and saved CSV results to '%s'.", len(results), out_dir)
    return results


def export_dashboard_pngs(
    results: dict[str, pd.DataFrame],
    v1_path: Path = DASHBOARD_V1_PNG,
    v2_path: Path = DASHBOARD_V2_PNG,
    logger: logging.Logger | None = None,
) -> tuple[Path, Path]:
    """Render both v1 (initial) and v2 (improved after feedback) 5-chart PNG dashboards."""
    sns.set_theme(style="whitegrid", context="notebook")
    v1_path.parent.mkdir(parents=True, exist_ok=True)

    df_bar = results["01_bar_category_revenue"]
    df_line = results["02_line_monthly_revenue"]
    df_pie = results["03_pie_currency_share"]
    df_kpi = results["04_metric_kpis"].iloc[0]
    df_tbl = results["05_table_port_sla_summary"]

    # ---- Dashboard v1 (Initial 5-chart layout) ----
    fig = plt.figure(figsize=(18, 11), facecolor="#F8FAFC")
    gs = gridspec.GridSpec(3, 2, height_ratios=[0.55, 1.35, 1.35], hspace=0.42, wspace=0.22)
    fig.suptitle(
        "TradeSight Export BI Dashboard (v1 — Initial Superset Layout)",
        fontsize=17,
        fontweight="bold",
        color="#0F172A",
        y=0.97,
    )

    ax_kpi = fig.add_subplot(gs[0, :])
    ax_kpi.axis("off")
    ax_kpi.add_patch(Rectangle((0.02, 0.08), 0.96, 0.84, facecolor="#1E293B", edgecolor="#334155", linewidth=1.5))
    ax_kpi.text(
        0.5,
        0.60,
        f"INR {df_kpi['realized_revenue_inr_cr']:.2f} Cr",
        ha="center",
        va="center",
        fontsize=26,
        fontweight="bold",
        color="#38BDF8",
    )
    ax_kpi.text(
        0.5,
        0.24,
        f"METRIC CARD: Total Realized Export Revenue ({int(df_kpi['total_orders']):,} Orders)",
        ha="center",
        va="center",
        fontsize=11,
        color="#E2E8F0",
    )

    ax_bar = fig.add_subplot(gs[1, 0])
    sns.barplot(data=df_bar, x="product_category", y="realized_revenue_inr_cr", color="#2563EB", ax=ax_bar)
    ax_bar.set_title("1. BAR CHART: Realized Revenue (INR Cr) by Category", fontweight="bold")
    ax_bar.set_xlabel("")
    ax_bar.set_ylabel("Revenue (INR Cr)")
    ax_bar.tick_params(axis="x", rotation=15)

    ax_line = fig.add_subplot(gs[1, 1])
    ax_line.plot(df_line["order_month"], df_line["realized_revenue_inr_cr"], marker="o", color="#0EA5E9", linewidth=2.2)
    ax_line.set_title("2. LINE CHART: Monthly Realized Revenue Trend (INR Cr)", fontweight="bold")
    ax_line.set_ylabel("Revenue (INR Cr)")
    ax_line.tick_params(axis="x", rotation=35)

    ax_pie = fig.add_subplot(gs[2, 0])
    ax_pie.pie(
        df_pie["realized_revenue_inr_cr"],
        labels=df_pie["settlement_currency"],
        autopct="%1.1f%%",
        startangle=140,
        textprops={"fontsize": 8},
    )
    ax_pie.set_title("3. PIE CHART: Revenue Share by Currency (All 10 Slices)", fontweight="bold")

    ax_tbl = fig.add_subplot(gs[2, 1])
    ax_tbl.axis("off")
    ax_tbl.set_title("4. TABLE: Origin Port x Shipping Mode SLA Summary", fontweight="bold", pad=8)
    tbl1 = ax_tbl.table(
        cellText=df_tbl[["origin_port", "shipping_mode", "orders", "revenue_inr_cr", "on_time_pct", "compliance_exception_pct"]].astype(str).values.tolist(),
        colLabels=["Origin Port", "Mode", "Orders", "Rev (Cr)", "On-Time %", "Excep %"],
        colWidths=[0.32, 0.16, 0.12, 0.13, 0.14, 0.13],
        loc="center",
        cellLoc="center",
    )
    tbl1.auto_set_font_size(False)
    tbl1.set_fontsize(8.5)
    tbl1.scale(1.0, 1.45)

    fig.savefig(v1_path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    # ---- Dashboard v2 (Improved after Colleague Feedback) ----
    fig2 = plt.figure(figsize=(18, 11.5), facecolor="#F8FAFC")
    gs2 = gridspec.GridSpec(3, 2, height_ratios=[0.68, 1.35, 1.40], hspace=0.44, wspace=0.22)
    fig2.suptitle(
        "TradeSight Export BI Dashboard (v2 — Improved After Colleague Feedback)",
        fontsize=17,
        fontweight="bold",
        color="#0F172A",
        y=0.97,
    )

    # Improvement 1: Multi-KPI Executive Banner (Revenue + Gross Profit/Margin + FX Impact + On-Time %)
    ax2_kpi = fig2.add_subplot(gs2[0, :])
    ax2_kpi.axis("off")
    kpi_cards = [
        ("TOTAL REALIZED REVENUE", f"INR {df_kpi['realized_revenue_inr_cr']:.2f} Cr", f"{int(df_kpi['total_orders']):,} Export Orders", "#1E293B", "#38BDF8"),
        ("GROSS PROFIT & MARGIN", f"INR {df_kpi['gross_profit_inr_cr']:.2f} Cr", f"Avg Margin: {df_kpi['avg_margin_pct']:.2f}%", "#1E293B", "#4ADE80"),
        ("NET FX GAIN / LOSS", f"INR {df_kpi['net_fx_impact_inr_lakhs']:.2f} L", "Currency Hedge Alert", "#450A0A", "#F87171"),
        ("ON-TIME DELIVERY SLA", f"{df_kpi['on_time_delivery_pct']:.2f}%", "Delivered Shipments", "#1E293B", "#FACC15"),
    ]
    for idx, (label, val, sub, bg, fg) in enumerate(kpi_cards):
        x0 = 0.01 + idx * 0.247
        ax2_kpi.add_patch(Rectangle((x0, 0.06), 0.232, 0.88, facecolor=bg, edgecolor="#475569", linewidth=1.2))
        ax2_kpi.text(x0 + 0.116, 0.74, label, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#CBD5E1")
        ax2_kpi.text(x0 + 0.116, 0.46, val, ha="center", va="center", fontsize=17, fontweight="bold", color=fg)
        ax2_kpi.text(x0 + 0.116, 0.18, sub, ha="center", va="center", fontsize=8.5, color="#E2E8F0")

    # Bar chart with direct data labels + margin % annotations
    ax2_bar = fig2.add_subplot(gs2[1, 0])
    sns.barplot(data=df_bar, x="product_category", y="realized_revenue_inr_cr", palette="Blues_d", hue="product_category", legend=False, ax=ax2_bar)
    for idx, (_, row) in enumerate(df_bar.reset_index(drop=True).iterrows()):
        h = float(row["realized_revenue_inr_cr"])
        ax2_bar.text(
            idx,
            h + 1.5,
            f"{h:.1f} Cr\n({float(row['avg_margin_pct']):.1f}%)",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            color="#1E3A8A",
        )
    ax2_bar.set_ylim(0, df_bar["realized_revenue_inr_cr"].max() * 1.24)
    ax2_bar.set_title("1. BAR CHART: Category Revenue (Cr) & Avg Margin %", fontweight="bold")
    ax2_bar.set_xlabel("")
    ax2_bar.set_ylabel("Realized Revenue (INR Cr)")
    ax2_bar.tick_params(axis="x", rotation=12)

    # Line chart with dual series (Revenue + Gross Profit trend)
    ax2_line = fig2.add_subplot(gs2[1, 1])
    ax2_line.plot(df_line["order_month"], df_line["realized_revenue_inr_cr"], marker="o", color="#2563EB", linewidth=2.2, label="Realized Revenue (Cr)")
    ax2_line.plot(df_line["order_month"], df_line["gross_profit_inr_cr"], marker="s", color="#16A34A", linewidth=2.0, label="Gross Profit (Cr)")
    ax2_line.fill_between(df_line["order_month"], df_line["gross_profit_inr_cr"], alpha=0.12, color="#16A34A")
    ax2_line.set_title("2. LINE CHART: Monthly Realized Revenue vs Gross Profit", fontweight="bold")
    ax2_line.set_ylabel("INR Crores")
    ax2_line.legend(loc="upper left", fontsize=8.5)
    ax2_line.tick_params(axis="x", rotation=35)

    # Improvement 2: Pie chart grouped Top 5 + "Other" to eliminate slice clutter
    top5 = df_pie.head(5).copy()
    others_rev = round(float(df_pie.iloc[5:]["realized_revenue_inr_cr"].sum()), 2)
    pie_df_grouped = pd.concat(
        [top5[["settlement_currency", "realized_revenue_inr_cr"]],
         pd.DataFrame([{"settlement_currency": f"Other ({len(df_pie) - 5})", "realized_revenue_inr_cr": others_rev}])],
        ignore_index=True,
    )
    ax2_pie = fig2.add_subplot(gs2[2, 0])
    ax2_pie.pie(
        pie_df_grouped["realized_revenue_inr_cr"],
        labels=pie_df_grouped["settlement_currency"],
        autopct="%1.1f%%",
        startangle=135,
        pctdistance=0.76,
        colors=sns.color_palette("Set2", len(pie_df_grouped)),
        textprops={"fontsize": 9.5, "fontweight": "bold"},
    )
    ax2_pie.set_title("3. PIE CHART: Top 5 Currencies + Other Share (De-cluttered)", fontweight="bold")

    # Improvement 3: Exception-highlighted Operational SLA Table
    ax2_tbl = fig2.add_subplot(gs2[2, 1])
    ax2_tbl.axis("off")
    ax2_tbl.set_title("4. TABLE: Origin Port SLA (Red Highlight >= 16% Exception Rate)", fontweight="bold", pad=8)
    tbl_cols = ["origin_port", "shipping_mode", "orders", "revenue_inr_cr", "avg_transit_days", "on_time_pct", "compliance_exception_pct"]
    tbl2 = ax2_tbl.table(
        cellText=df_tbl[tbl_cols].astype(str).values.tolist(),
        colLabels=["Origin Port", "Mode", "Orders", "Rev (Cr)", "Transit (d)", "On-Time %", "Excep %"],
        colWidths=[0.30, 0.14, 0.10, 0.11, 0.12, 0.12, 0.11],
        loc="center",
        cellLoc="center",
    )
    tbl2.auto_set_font_size(False)
    tbl2.set_fontsize(8.3)
    tbl2.scale(1.0, 1.48)
    for col_idx in range(len(tbl_cols)):
        tbl2[(0, col_idx)].set_facecolor("#1E293B")
        tbl2[(0, col_idx)].set_text_props(color="white", fontweight="bold")
    for row_idx, (_, row) in enumerate(df_tbl.iterrows(), start=1):
        bg_row = "#FEE2E2" if float(row["compliance_exception_pct"]) >= 16.0 else "#FFFFFF"
        for col_idx in range(len(tbl_cols)):
            tbl2[(row_idx, col_idx)].set_facecolor(bg_row)

    fig2.savefig(v2_path, dpi=150, bbox_inches="tight")
    plt.close(fig2)

    if logger:
        logger.info("Exported dashboard PNGs: '%s' and '%s'.", v1_path, v2_path)
    return v1_path, v2_path


def write_summary_report(results: dict[str, pd.DataFrame], logger: logging.Logger | None = None) -> None:
    """Write `results/bi_sql_summary.md` documenting all 5 chart datasets."""
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sections = [
        "# W6D3: Apache Superset BI Dashboard — SQL Query Results Summary",
        "",
        f"*Generated At: {ts} | Source: `data/tradesight.db` (`1,250` orders)*",
        "",
        "## Dashboard Charts Exported",
        f"- **v1 Dashboard PNG:** `results/{DASHBOARD_V1_PNG.name}`",
        f"- **v2 Improved Dashboard PNG:** `results/{DASHBOARD_V2_PNG.name}`",
        "",
    ]
    for name, df in results.items():
        sections.extend([f"### `{name}`", "", str(df.to_markdown(index=False)), ""])

    BI_SUMMARY_MD.write_text("\n".join(sections), encoding="utf-8")
    if logger:
        logger.info("Saved BI SQL summary to '%s'.", BI_SUMMARY_MD)


def main() -> int:
    """Build databases, execute 5 BI SQL queries, and export v1 + v2 PNG dashboards."""
    logger = configure_logging()
    logger.info("Starting W6D3 Apache Superset BI Dashboard pipeline.")
    try:
        build_sqlite_and_postgres_seed(logger=logger)
        results = run_bi_sql_queries(logger=logger)
        export_dashboard_pngs(results, logger=logger)
        write_summary_report(results, logger=logger)
        logger.info("W6D3 BI Dashboard pipeline completed cleanly.")
        return 0
    except Exception as exc:
        logger.error("W6D3 pipeline failed: %s", exc, exc_info=True)
        print(f"\n[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
