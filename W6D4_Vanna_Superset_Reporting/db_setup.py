"""
Database & Executive Views setup for W6D4 Combining Vanna + Superset Reporting.

Builds `data/tradesight_exec.db` (SQLite) and `data/init_postgres_exec.sql`
(PostgreSQL seed for Apache Superset Docker) from the TradeSight B2B CSVs,
including executive BI views for C-Suite KPIs and category performance.
"""

from __future__ import annotations

import csv
import datetime
import sqlite3
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent

RAW_ORDERS = REPO_ROOT / "da_b2b_orders.csv"
RAW_CUSTOMERS = REPO_ROOT / "da_customer_profiles.csv"
RAW_PRODUCTS = REPO_ROOT / "da_product_catalogue.csv"

DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "tradesight_exec.db"
DEFAULT_PG_SEED_PATH = DATA_DIR / "init_postgres_exec.sql"


def _sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return str(val)
    return "'" + str(val).replace("'", "''") + "'"


def ensure_exec_databases(
    db_path: Path = DEFAULT_DB_PATH,
    pg_seed_path: Path = DEFAULT_PG_SEED_PATH,
    force_rebuild: bool = False,
) -> Path:
    """Build SQLite Star Schema + Executive Views and export PostgreSQL Docker init script."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists() and pg_seed_path.exists() and not force_rebuild:
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM fct_export_orders;").fetchone()[0]
            if count > 0:
                return db_path
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    for src in (RAW_ORDERS, RAW_CUSTOMERS, RAW_PRODUCTS):
        if not src.exists():
            raise FileNotFoundError(f"Required source CSV not found: {src}")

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

        booking_fx = float(rec["booking_fx_rate"])
        settlement_fx = float(rec["settlement_fx_rate"])
        rec["booking_fx_rate"] = booking_fx
        rec["settlement_fx_rate"] = settlement_fx
        rec["order_value_inr_booked"] = float(rec["order_value_inr_booked"])
        rec["order_value_inr_realized"] = float(rec["order_value_inr_realized"])
        rec["fx_gain_loss_inr"] = float(rec["fx_gain_loss_inr"])

        fx_drift = round(((settlement_fx - booking_fx) / booking_fx) * 100.0, 3)
        rec["fx_drift_pct"] = fx_drift
        abs_drift = abs(fx_drift)
        if abs_drift > 3.0:
            rec["fx_exposure_tier"] = "High Volatility (>3%)"
        elif abs_drift >= 1.0:
            rec["fx_exposure_tier"] = "Moderate Volatility (1-3%)"
        else:
            rec["fx_exposure_tier"] = "Stable (<1%)"

        rec["cogs_inr"] = float(rec["cogs_inr"])
        rec["shipping_cost_inr"] = float(rec["shipping_cost_inr"])
        rec["customs_handling_inr"] = float(rec["customs_handling_inr"])
        rec["total_cost_inr"] = float(rec["total_cost_inr"])
        rec["gross_profit_inr"] = float(rec["gross_profit_inr"])

        margin_pct = float(rec["profit_margin_pct"])
        rec["profit_margin_pct"] = margin_pct
        if margin_pct >= 30.0:
            rec["margin_tier"] = "High Margin (>=30%)"
        elif margin_pct >= 25.0:
            rec["margin_tier"] = "Standard Margin (25-30%)"
        else:
            rec["margin_tier"] = "Compressed Margin (<25%)"

        d_disp = datetime.datetime.strptime(str(rec["dispatch_date"]), "%Y-%m-%d").date()
        d_target = datetime.datetime.strptime(str(rec["target_delivery_date"]), "%Y-%m-%d").date()
        rec["target_transit_days"] = (d_target - d_disp).days

        actual_str = str(rec.get("actual_delivery_date") or "").strip()
        if actual_str:
            d_act = datetime.datetime.strptime(actual_str, "%Y-%m-%d").date()
            rec["actual_delivery_date"] = actual_str
            rec["transit_days"] = int(rec["transit_days"])
            delay = (d_act - d_target).days
            rec["transit_delay_days"] = delay
            rec["is_delayed"] = 1 if delay > 0 else 0
        else:
            rec["actual_delivery_date"] = None
            rec["transit_days"] = None
            rec["transit_delay_days"] = None
            rec["is_delayed"] = 0

        comp_delay = int(rec["compliance_delay_days"])
        rec["compliance_delay_days"] = comp_delay
        if rec["compliance_status"] == "Compliant":
            rec["compliance_risk_level"] = "Compliant"
        elif comp_delay >= 5:
            rec["compliance_risk_level"] = "High Risk (>=5d delay)"
        else:
            rec["compliance_risk_level"] = "Low/Medium Risk (<5d delay)"

        cleaned_orders.append(rec)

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
        fx_drift_pct NUMERIC(6, 3) NOT NULL,
        fx_exposure_tier VARCHAR(50) NOT NULL,
        shipping_mode VARCHAR(30) NOT NULL,
        origin_port VARCHAR(100) NOT NULL,
        destination_country VARCHAR(100) NOT NULL,
        destination_port VARCHAR(150) NOT NULL,
        dispatch_date VARCHAR(20) NOT NULL,
        target_delivery_date VARCHAR(20) NOT NULL,
        actual_delivery_date VARCHAR(20),
        target_transit_days INTEGER,
        transit_days INTEGER,
        transit_delay_days INTEGER,
        is_delayed INTEGER,
        shipment_status VARCHAR(50) NOT NULL,
        compliance_status VARCHAR(50) NOT NULL,
        compliance_flag_type VARCHAR(100) NOT NULL,
        compliance_delay_days INTEGER NOT NULL,
        compliance_risk_level VARCHAR(30) NOT NULL,
        cogs_inr NUMERIC(14, 2) NOT NULL,
        shipping_cost_inr NUMERIC(14, 2) NOT NULL,
        customs_handling_inr NUMERIC(14, 2) NOT NULL,
        total_cost_inr NUMERIC(14, 2) NOT NULL,
        gross_profit_inr NUMERIC(14, 2) NOT NULL,
        profit_margin_pct NUMERIC(6, 2) NOT NULL,
        margin_tier VARCHAR(50) NOT NULL,
        FOREIGN KEY (customer_id) REFERENCES dim_customers(customer_id),
        FOREIGN KEY (product_id) REFERENCES dim_products(product_id)
    );
    """.strip()

    views_sql = """
    CREATE VIEW IF NOT EXISTS vw_c_suite_kpis AS
    SELECT
        COUNT(order_id) AS total_orders,
        ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr,
        ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr,
        ROUND(CAST(AVG(profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct,
        ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_impact_inr_lakhs,
        ROUND(
            CAST(
                AVG(CASE WHEN actual_delivery_date IS NOT NULL THEN
                    (CASE WHEN shipment_status = 'Delivered On-Time' THEN 100.0 ELSE 0.0 END)
                END) AS NUMERIC
            ),
            2
        ) AS on_time_delivery_pct
    FROM fct_export_orders;

    CREATE VIEW IF NOT EXISTS vw_category_executive AS
    SELECT
        p.category AS product_category,
        COUNT(o.order_id) AS orders,
        ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr,
        ROUND(CAST(SUM(o.gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr,
        ROUND(CAST(AVG(o.profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct
    FROM fct_export_orders AS o
    JOIN dim_products AS p ON o.product_id = p.product_id
    GROUP BY p.category;
    """.strip()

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

    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(ddl_sql + "\n" + views_sql)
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
                :order_value_inr_realized, :fx_gain_loss_inr, :fx_drift_pct,
                :fx_exposure_tier, :shipping_mode, :origin_port, :destination_country,
                :destination_port, :dispatch_date, :target_delivery_date,
                :actual_delivery_date, :target_transit_days, :transit_days,
                :transit_delay_days, :is_delayed, :shipment_status, :compliance_status,
                :compliance_flag_type, :compliance_delay_days, :compliance_risk_level,
                :cogs_inr, :shipping_cost_inr, :customs_handling_inr, :total_cost_inr,
                :gross_profit_inr, :profit_margin_pct, :margin_tier
            );
            """,
            cleaned_orders,
        )
        conn.commit()
    finally:
        conn.close()

    pg_lines = ["-- Auto-generated PostgreSQL init script for W6D4 Executive Reporting", ddl_sql, ""]
    for row in countries:
        pg_lines.append(f"INSERT INTO dim_countries VALUES ({', '.join(_sql_literal(v) for v in row)}) ON CONFLICT DO NOTHING;")

    cust_cols = (
        "customer_id", "company_name", "country", "country_code", "region",
        "settlement_currency", "preferred_port", "client_tier", "payment_terms",
        "credit_limit_usd", "reliability_score_pct", "onboarding_date",
    )
    for c in customers:
        pg_lines.append(f"INSERT INTO dim_customers VALUES ({', '.join(_sql_literal(c[k]) for k in cust_cols)}) ON CONFLICT DO NOTHING;")

    prod_cols = (
        "product_id", "product_name", "category", "hs_code", "unit_cost_inr",
        "base_price_usd", "export_incentive_rate", "requires_special_license", "unit_weight_kg",
    )
    for p in products:
        pg_lines.append(f"INSERT INTO dim_products VALUES ({', '.join(_sql_literal(p[k]) for k in prod_cols)}) ON CONFLICT DO NOTHING;")

    order_cols = (
        "order_id", "order_date", "customer_id", "product_id", "order_quantity",
        "settlement_currency", "unit_price_foreign", "order_value_foreign",
        "booking_fx_rate", "settlement_fx_rate", "order_value_inr_booked",
        "order_value_inr_realized", "fx_gain_loss_inr", "fx_drift_pct",
        "fx_exposure_tier", "shipping_mode", "origin_port", "destination_country",
        "destination_port", "dispatch_date", "target_delivery_date",
        "actual_delivery_date", "target_transit_days", "transit_days",
        "transit_delay_days", "is_delayed", "shipment_status", "compliance_status",
        "compliance_flag_type", "compliance_delay_days", "compliance_risk_level",
        "cogs_inr", "shipping_cost_inr", "customs_handling_inr", "total_cost_inr",
        "gross_profit_inr", "profit_margin_pct", "margin_tier",
    )
    for o in cleaned_orders:
        pg_lines.append(f"INSERT INTO fct_export_orders VALUES ({', '.join(_sql_literal(o[k]) for k in order_cols)}) ON CONFLICT DO NOTHING;")

    pg_lines.extend(["", views_sql, ""])
    pg_seed_path.parent.mkdir(parents=True, exist_ok=True)
    pg_seed_path.write_text("\n".join(pg_lines), encoding="utf-8")
    return db_path
