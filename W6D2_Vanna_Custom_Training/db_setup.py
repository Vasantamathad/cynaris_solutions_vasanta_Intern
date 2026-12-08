"""
Database setup utility for W6D2 Vanna Custom SQL Patterns Training.

Builds `data/tradesight.db` from the TradeSight B2B Export CSVs
(`da_b2b_orders.csv`, `da_customer_profiles.csv`, `da_product_catalogue.csv`)
with engineered FX volatility, margin tiers, SLA delay metrics, and compliance risk fields.
"""

from __future__ import annotations

import csv
import datetime
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent

RAW_ORDERS = REPO_ROOT / "da_b2b_orders.csv"
RAW_CUSTOMERS = REPO_ROOT / "da_customer_profiles.csv"
RAW_PRODUCTS = REPO_ROOT / "da_product_catalogue.csv"

DEFAULT_DB_PATH = BASE_DIR / "data" / "tradesight.db"


def ensure_tradesight_db(db_path: Path = DEFAULT_DB_PATH, force_rebuild: bool = False) -> Path:
    """Create and populate the TradeSight SQLite Star Schema if missing or rebuilt."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists() and not force_rebuild:
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM fct_export_orders;").fetchone()[0]
            if count > 0:
                return db_path
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    for csv_file in (RAW_ORDERS, RAW_CUSTOMERS, RAW_PRODUCTS):
        if not csv_file.exists():
            raise FileNotFoundError(f"Required source CSV not found: {csv_file}")

    with RAW_CUSTOMERS.open("r", encoding="utf-8-sig") as f:
        customers = list(csv.DictReader(f))
    with RAW_PRODUCTS.open("r", encoding="utf-8-sig") as f:
        products = list(csv.DictReader(f))
    with RAW_ORDERS.open("r", encoding="utf-8-sig") as f:
        orders = list(csv.DictReader(f))

    for c in customers:
        c["credit_limit_usd"] = float(c["credit_limit_usd"])
        c["reliability_score_pct"] = float(c["reliability_score_pct"])

    for p in products:
        p["unit_cost_inr"] = float(p["unit_cost_inr"])
        p["base_price_usd"] = float(p["base_price_usd"])
        p["export_incentive_rate"] = float(p["export_incentive_rate"])
        p["requires_special_license"] = 1 if str(p["requires_special_license"]).lower() in {"true", "1"} else 0
        p["unit_weight_kg"] = float(p["unit_weight_kg"])

    cleaned_orders: list[dict] = []
    for o in orders:
        rec = dict(o)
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

        d_disp = datetime.datetime.strptime(rec["dispatch_date"], "%Y-%m-%d").date()
        d_target = datetime.datetime.strptime(rec["target_delivery_date"], "%Y-%m-%d").date()
        rec["target_transit_days"] = (d_target - d_disp).days

        actual_str = (rec.get("actual_delivery_date") or "").strip()
        if actual_str:
            d_act = datetime.datetime.strptime(actual_str, "%Y-%m-%d").date()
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

    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE dim_countries (
                country_name TEXT PRIMARY KEY,
                country_code TEXT NOT NULL,
                region TEXT NOT NULL,
                default_currency TEXT NOT NULL,
                base_fx_rate REAL NOT NULL
            );

            CREATE TABLE dim_customers (
                customer_id TEXT PRIMARY KEY,
                company_name TEXT NOT NULL,
                country TEXT NOT NULL,
                country_code TEXT NOT NULL,
                region TEXT NOT NULL,
                settlement_currency TEXT NOT NULL,
                preferred_port TEXT NOT NULL,
                client_tier TEXT NOT NULL,
                payment_terms TEXT NOT NULL,
                credit_limit_usd REAL NOT NULL,
                reliability_score_pct REAL NOT NULL,
                onboarding_date TEXT NOT NULL
            );

            CREATE TABLE dim_products (
                product_id TEXT PRIMARY KEY,
                product_name TEXT NOT NULL,
                category TEXT NOT NULL,
                hs_code TEXT NOT NULL,
                unit_cost_inr REAL NOT NULL,
                base_price_usd REAL NOT NULL,
                export_incentive_rate REAL NOT NULL,
                requires_special_license INTEGER NOT NULL,
                unit_weight_kg REAL NOT NULL
            );

            CREATE TABLE fct_export_orders (
                order_id TEXT PRIMARY KEY,
                order_date TEXT NOT NULL,
                customer_id TEXT NOT NULL,
                product_id TEXT NOT NULL,
                order_quantity INTEGER NOT NULL,
                settlement_currency TEXT NOT NULL,
                unit_price_foreign REAL NOT NULL,
                order_value_foreign REAL NOT NULL,
                booking_fx_rate REAL NOT NULL,
                settlement_fx_rate REAL NOT NULL,
                order_value_inr_booked REAL NOT NULL,
                order_value_inr_realized REAL NOT NULL,
                fx_gain_loss_inr REAL NOT NULL,
                fx_drift_pct REAL NOT NULL,
                fx_exposure_tier TEXT NOT NULL,
                shipping_mode TEXT NOT NULL,
                origin_port TEXT NOT NULL,
                destination_country TEXT NOT NULL,
                destination_port TEXT NOT NULL,
                dispatch_date TEXT NOT NULL,
                target_delivery_date TEXT NOT NULL,
                actual_delivery_date TEXT,
                target_transit_days INTEGER,
                transit_days INTEGER,
                transit_delay_days INTEGER,
                is_delayed INTEGER,
                shipment_status TEXT NOT NULL,
                compliance_status TEXT NOT NULL,
                compliance_flag_type TEXT NOT NULL,
                compliance_delay_days INTEGER NOT NULL,
                compliance_risk_level TEXT NOT NULL,
                cogs_inr REAL NOT NULL,
                shipping_cost_inr REAL NOT NULL,
                customs_handling_inr REAL NOT NULL,
                total_cost_inr REAL NOT NULL,
                gross_profit_inr REAL NOT NULL,
                profit_margin_pct REAL NOT NULL,
                margin_tier TEXT NOT NULL,
                FOREIGN KEY (customer_id) REFERENCES dim_customers(customer_id),
                FOREIGN KEY (product_id) REFERENCES dim_products(product_id)
            );

            CREATE VIEW vw_c_suite_kpis AS
            SELECT
                COUNT(order_id) AS total_orders,
                ROUND(SUM(order_value_inr_booked), 2) AS total_revenue_booked_inr,
                ROUND(SUM(order_value_inr_realized), 2) AS total_revenue_realized_inr,
                ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_impact_inr,
                ROUND(SUM(gross_profit_inr), 2) AS total_gross_profit_inr,
                ROUND((SUM(gross_profit_inr) / SUM(order_value_inr_realized)) * 100.0, 2) AS gross_profit_margin_pct
            FROM fct_export_orders;
            """
        )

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

    return db_path
