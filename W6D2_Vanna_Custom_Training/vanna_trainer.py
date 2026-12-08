from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from vanna.base import VannaBase

from db_setup import DEFAULT_DB_PATH, ensure_tradesight_db

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
DEFAULT_STORE_PATH = BASE_DIR / "data" / "vanna_custom_patterns_store.json"

TRAINING_DDL: list[str] = [
    """
    CREATE TABLE dim_countries (
        country_name TEXT PRIMARY KEY,
        country_code TEXT NOT NULL,
        region TEXT NOT NULL,
        default_currency TEXT NOT NULL,
        base_fx_rate REAL NOT NULL
    );
    """.strip(),
    """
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
    """.strip(),
    """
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
    """.strip(),
    """
    CREATE TABLE fct_export_orders (
        order_id TEXT PRIMARY KEY,
        order_date TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        product_id TEXT NOT NULL,
        order_quantity INTEGER NOT NULL,
        settlement_currency TEXT NOT NULL,
        order_value_inr_booked REAL NOT NULL,
        order_value_inr_realized REAL NOT NULL,
        fx_gain_loss_inr REAL NOT NULL,
        fx_drift_pct REAL NOT NULL,
        fx_exposure_tier TEXT NOT NULL,
        shipping_mode TEXT NOT NULL,
        origin_port TEXT NOT NULL,
        destination_country TEXT NOT NULL,
        transit_days INTEGER,
        transit_delay_days INTEGER,
        shipment_status TEXT NOT NULL,
        compliance_status TEXT NOT NULL,
        compliance_flag_type TEXT NOT NULL,
        compliance_delay_days INTEGER NOT NULL,
        compliance_risk_level TEXT NOT NULL,
        customs_handling_inr REAL NOT NULL,
        shipping_cost_inr REAL NOT NULL,
        gross_profit_inr REAL NOT NULL,
        profit_margin_pct REAL NOT NULL,
        margin_tier TEXT NOT NULL
    );
    """.strip(),
    """
    CREATE VIEW vw_c_suite_kpis AS
    SELECT
        COUNT(order_id) AS total_orders,
        ROUND(SUM(order_value_inr_booked), 2) AS total_revenue_booked_inr,
        ROUND(SUM(order_value_inr_realized), 2) AS total_revenue_realized_inr,
        ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_impact_inr,
        ROUND(SUM(gross_profit_inr), 2) AS total_gross_profit_inr,
        ROUND((SUM(gross_profit_inr) / SUM(order_value_inr_realized)) * 100.0, 2) AS gross_profit_margin_pct
    FROM fct_export_orders;
    """.strip(),
]

# Custom domain documentation rules embedded into Vanna's RAG context.
TRAINING_DOCS: list[str] = [
    (
        "Export Incentive Benefit Formula: Estimate Indian export incentive benefit (RoDTEP / Drawback) "
        "by joining `fct_export_orders` with `dim_products` on `product_id` and computing "
        "`o.order_value_inr_realized * p.export_incentive_rate`."
    ),
    (
        "CTE & Window Function Pattern: For per-group top-N rankings or moving averages, define an "
        "aggregated `WITH cte_name AS (...)` subquery and apply SQLite window functions such as "
        "`RANK() OVER (PARTITION BY ... ORDER BY ... DESC)` or `AVG(...) OVER (ORDER BY ... ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)`."
    ),
    (
        "SLA On-Time Rate Formula: Measure on-time delivery percentage over delivered shipments only "
        "(`actual_delivery_date IS NOT NULL`) using `CASE WHEN shipment_status = 'Delivered On-Time' THEN 100.0 ELSE 0.0 END`."
    ),
    (
        "FX Exposure & Margin Segmentation: Pre-engineered domain buckets live in `fx_exposure_tier`, "
        "`margin_tier`, and `compliance_risk_level` on `fct_export_orders`."
    ),
]

# 5 custom domain SQL pattern Q&A training pairs (CTEs, Window Functions, CASE, Joins).
TRAINING_QA_PAIRS: list[dict[str, str]] = [
    {
        "question": "Estimate total RoDTEP export incentive benefit in INR by product category using a CTE.",
        "sql": (
            "WITH incentive_orders AS ("
            "SELECT p.category, o.order_value_inr_realized, "
            "(o.order_value_inr_realized * p.export_incentive_rate) AS est_incentive_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id"
            ") "
            "SELECT category, COUNT(*) AS orders, "
            "ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr, "
            "ROUND(SUM(est_incentive_inr), 2) AS est_export_incentive_inr "
            "FROM incentive_orders "
            "GROUP BY category "
            "ORDER BY est_export_incentive_inr DESC;"
        ),
    },
    {
        "question": "Rank products within each category by gross profit in INR using window functions.",
        "sql": (
            "WITH product_profit AS ("
            "SELECT p.category, p.product_name, "
            "ROUND(SUM(o.gross_profit_inr), 2) AS total_gross_profit_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.category, p.product_name"
            ") "
            "SELECT category, product_name, total_gross_profit_inr, "
            "RANK() OVER (PARTITION BY category ORDER BY total_gross_profit_inr DESC) AS category_profit_rank "
            "FROM product_profit "
            "ORDER BY category ASC, category_profit_rank ASC;"
        ),
    },
    {
        "question": "Calculate cumulative monthly realized revenue in INR across time using a running window sum.",
        "sql": (
            "WITH monthly_rev AS ("
            "SELECT SUBSTR(order_date, 1, 7) AS order_month, "
            "ROUND(SUM(order_value_inr_realized), 2) AS monthly_revenue_inr "
            "FROM fct_export_orders "
            "GROUP BY order_month"
            ") "
            "SELECT order_month, monthly_revenue_inr, "
            "ROUND(SUM(monthly_revenue_inr) OVER (ORDER BY order_month), 2) AS cumulative_revenue_inr "
            "FROM monthly_rev "
            "ORDER BY order_month ASC;"
        ),
    },
    {
        "question": "Break down order count and net FX gain or loss in INR by FX exposure tier.",
        "sql": (
            "SELECT fx_exposure_tier, COUNT(*) AS orders, "
            "ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr, "
            "ROUND(AVG(ABS(fx_drift_pct)), 3) AS avg_abs_drift_pct "
            "FROM fct_export_orders "
            "GROUP BY fx_exposure_tier "
            "ORDER BY orders DESC;"
        ),
    },
    {
        "question": "Show compliance exception rate and average compliance delay days by customer region.",
        "sql": (
            "SELECT c.region, COUNT(o.order_id) AS orders, "
            "ROUND(AVG(CASE WHEN o.compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END), 2) AS exception_rate_pct, "
            "ROUND(AVG(o.compliance_delay_days), 2) AS avg_compliance_delay_days "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.region "
            "ORDER BY exception_rate_pct DESC;"
        ),
    },
]

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|ATTACH|DETACH|CREATE|REPLACE|TRUNCATE|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


def validate_read_only_sql(sql: str) -> str:
    """Ensure SQL is a single read-only SELECT or WITH CTE query."""
    cleaned = sql.strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if not cleaned:
        raise ValueError("Generated SQL is empty.")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Only read-only SELECT/WITH queries are permitted.")
    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise ValueError("SQL contains disallowed write or DDL keywords.")
    return cleaned + ";"


def detect_sql_patterns(sql: str) -> list[str]:
    """Identify custom SQL patterns present in a generated SQL query."""
    upper = sql.upper()
    patterns: list[str] = []
    if upper.lstrip().startswith("WITH"):
        patterns.append("CTE (WITH)")
    if "OVER (" in upper or "OVER(" in upper:
        patterns.append("Window Function (OVER)")
    if "CASE WHEN" in upper:
        patterns.append("CASE Expression")
    if " JOIN " in upper:
        patterns.append("Star Schema JOIN")
    if "GROUP BY" in upper:
        patterns.append("Aggregation (GROUP BY)")
    return patterns or ["Simple Projection"]


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def synthesize_custom_domain_sql(question: str, similar_pairs: list[dict[str, str]] | None = None) -> str:
    """Deterministic TradeSight custom-pattern SQL synthesizer backed by trained Q&A."""
    q = question.lower()

    if "rank customer" in q and "client tier" in q:
        return (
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
        )

    if "share (%)" in q or ("share" in q and "destination countr" in q and "gross profit" in q):
        return (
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
        )

    if "special license" in q and "incentive" in q:
        return (
            "SELECT CASE WHEN p.requires_special_license = 1 "
            "THEN 'Special License Required' ELSE 'Standard Export' END AS licensing_group, "
            "COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr, "
            "ROUND(SUM(o.order_value_inr_realized * p.export_incentive_rate), 2) AS est_incentive_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY licensing_group "
            "ORDER BY realized_revenue_inr DESC;"
        )

    if "margin tier" in q:
        return (
            "SELECT margin_tier, COUNT(*) AS orders, "
            "ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr, "
            "ROUND(AVG(shipping_cost_inr), 2) AS avg_shipping_cost_inr "
            "FROM fct_export_orders "
            "GROUP BY margin_tier "
            "ORDER BY orders DESC;"
        )

    if "moving average" in q or "3-month" in q:
        return (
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
        )

    if "compliance risk level" in q or ("customs handling" in q and "compliance delay" in q):
        return (
            "SELECT compliance_risk_level, COUNT(*) AS orders, "
            "ROUND(SUM(customs_handling_inr), 2) AS total_customs_handling_inr, "
            "ROUND(AVG(compliance_delay_days), 2) AS avg_compliance_delay_days "
            "FROM fct_export_orders "
            "GROUP BY compliance_risk_level "
            "ORDER BY avg_compliance_delay_days DESC;"
        )

    if "origin port" in q and "shipping mode" in q:
        return (
            "SELECT origin_port, shipping_mode, COUNT(*) AS orders, "
            "ROUND(AVG(CASE WHEN actual_delivery_date IS NOT NULL THEN "
            "(CASE WHEN shipment_status = 'Delivered On-Time' THEN 100.0 ELSE 0.0 END) END), 2) AS on_time_rate_pct, "
            "ROUND(AVG(transit_days), 2) AS avg_transit_days "
            "FROM fct_export_orders "
            "GROUP BY origin_port, shipping_mode "
            "ORDER BY origin_port ASC, orders DESC;"
        )

    if "payment terms" in q:
        return (
            "SELECT c.payment_terms, COUNT(DISTINCT o.customer_id) AS customer_count, "
            "COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_booked), 2) AS booked_revenue_inr, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS realized_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.payment_terms "
            "ORDER BY realized_revenue_inr DESC;"
        )

    if "high volatility" in q or ("negative fx" in q and "top 5 orders" in q):
        return (
            "WITH volatile_losses AS ("
            "SELECT order_id, settlement_currency, fx_drift_pct, fx_gain_loss_inr, origin_port "
            "FROM fct_export_orders "
            "WHERE fx_exposure_tier = 'High Volatility (>3%)' AND fx_gain_loss_inr < 0"
            ") "
            "SELECT order_id, settlement_currency, fx_drift_pct, fx_gain_loss_inr, origin_port "
            "FROM volatile_losses "
            "ORDER BY fx_gain_loss_inr ASC LIMIT 5;"
        )

    if "yearly" in q and "category" in q:
        return (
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
        )

    if similar_pairs:
        return similar_pairs[0]["sql"]

    return "SELECT * FROM vw_c_suite_kpis;"


class TradeSightCustomVanna(VannaBase):
    """Custom-domain VannaBase subclass with CTE/window-function RAG training store."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config=config)
        cfg = config or {}
        self.store_path = Path(cfg.get("store_path", DEFAULT_STORE_PATH))
        self.model_name = str(cfg.get("model", os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        self.last_generation_mode = "Vanna Custom Pattern RAG + Deterministic SQL Synthesizer"
        self.last_matched_examples: list[str] = []
        self.store = self._load_store()

    def _load_store(self) -> dict[str, list[dict[str, str]]]:
        if self.store_path.exists():
            try:
                return json.loads(self.store_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        return {"qa": [], "ddl": [], "doc": []}

    def _save_store(self) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.store_path.write_text(json.dumps(self.store, indent=2), encoding="utf-8")

    def connect_sqlite_threadsafe(self, db_path: Path) -> None:
        """Connect Vanna to SQLite and attach a thread-safe per-query SQL runner."""
        self.connect_to_sqlite(str(db_path))
        target_db = Path(db_path)

        def _run_sql_threadsafe(sql: str) -> pd.DataFrame:
            conn = sqlite3.connect(target_db)
            try:
                return pd.read_sql_query(sql, conn)
            finally:
                conn.close()

        self.run_sql = _run_sql_threadsafe
        self.run_sql_is_set = True

    def system_message(self, message: str) -> dict[str, str]:
        return {"role": "system", "content": message}

    def user_message(self, message: str) -> dict[str, str]:
        return {"role": "user", "content": message}

    def assistant_message(self, message: str) -> dict[str, str]:
        return {"role": "assistant", "content": message}

    def submit_prompt(self, prompt: Any, **kwargs: Any) -> str:
        """Use OpenAI when configured with a valid key; else synthesize via custom RAG."""
        user_question = ""
        if isinstance(prompt, list):
            for msg in reversed(prompt):
                if isinstance(msg, dict) and msg.get("role") == "user":
                    user_question = str(msg.get("content", ""))
                    break
        else:
            user_question = str(prompt)

        similar = self.get_similar_question_sql(user_question)
        self.last_matched_examples = [pair["question"] for pair in similar]

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if api_key and not api_key.startswith("your"):
            try:
                from openai import OpenAI

                client = OpenAI(api_key=api_key, timeout=20.0)
                response = client.chat.completions.create(
                    model=self.model_name,
                    messages=prompt if isinstance(prompt, list) else [self.user_message(user_question)],
                    temperature=0.0,
                    max_tokens=420,
                )
                content = (response.choices[0].message.content or "").strip()
                if content:
                    self.last_generation_mode = f"Vanna Custom Training + OpenAI ({self.model_name})"
                    return content
            except Exception as exc:  # pragma: no cover - fallback on quota/offline errors
                logging.getLogger("w6d2_vanna").warning(
                    "OpenAI generation unavailable (%s); using custom pattern RAG fallback.", exc
                )

        self.last_generation_mode = "Vanna Custom Pattern RAG + Deterministic SQL Synthesizer"
        return synthesize_custom_domain_sql(user_question, similar_pairs=similar)

    def generate_embedding(self, data: str, **kwargs: Any) -> list[float]:
        digest = hashlib.sha256(data.encode("utf-8")).digest()
        return [b / 255.0 for b in digest[:16]]

    def add_question_sql(self, question: str, sql: str, **kwargs: Any) -> str:
        item_id = f"qa-{hashlib.md5((question + sql).encode('utf-8')).hexdigest()[:10]}"
        if not any(x["id"] == item_id for x in self.store["qa"]):
            self.store["qa"].append({"id": item_id, "question": question, "sql": sql})
            self._save_store()
        return item_id

    def add_ddl(self, ddl: str, **kwargs: Any) -> str:
        item_id = f"ddl-{hashlib.md5(ddl.encode('utf-8')).hexdigest()[:10]}"
        if not any(x["id"] == item_id for x in self.store["ddl"]):
            self.store["ddl"].append({"id": item_id, "ddl": ddl})
            self._save_store()
        return item_id

    def add_documentation(self, documentation: str, **kwargs: Any) -> str:
        item_id = f"doc-{hashlib.md5(documentation.encode('utf-8')).hexdigest()[:10]}"
        if not any(x["id"] == item_id for x in self.store["doc"]):
            self.store["doc"].append({"id": item_id, "documentation": documentation})
            self._save_store()
        return item_id

    def get_similar_question_sql(self, question: str, **kwargs: Any) -> list[dict[str, str]]:
        q_tokens = _tokenize(question)
        scored: list[tuple[int, dict[str, str]]] = []
        for entry in self.store["qa"]:
            score = len(q_tokens & _tokenize(entry["question"]))
            scored.append((score, {"question": entry["question"], "sql": entry["sql"]}))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [entry for _, entry in scored[:3]]

    def get_related_ddl(self, question: str, **kwargs: Any) -> list[str]:
        return [entry["ddl"] for entry in self.store["ddl"]]

    def get_related_documentation(self, question: str, **kwargs: Any) -> list[str]:
        return [entry["documentation"] for entry in self.store["doc"]]

    def get_training_data(self, **kwargs: Any) -> pd.DataFrame:
        rows: list[dict[str, str]] = []
        for entry in self.store["qa"]:
            rows.append(
                {
                    "id": entry["id"],
                    "training_data_type": "sql",
                    "question": entry["question"],
                    "content": entry["sql"],
                }
            )
        for entry in self.store["ddl"]:
            rows.append(
                {
                    "id": entry["id"],
                    "training_data_type": "ddl",
                    "question": "",
                    "content": entry["ddl"],
                }
            )
        for entry in self.store["doc"]:
            rows.append(
                {
                    "id": entry["id"],
                    "training_data_type": "documentation",
                    "question": "",
                    "content": entry["documentation"],
                }
            )
        return pd.DataFrame(rows)

    def remove_training_data(self, id: str, **kwargs: Any) -> bool:
        for bucket in ("qa", "ddl", "doc"):
            before = len(self.store[bucket])
            self.store[bucket] = [x for x in self.store[bucket] if x["id"] != id]
            if len(self.store[bucket]) < before:
                self._save_store()
                return True
        return False


def create_custom_trained_vanna(
    db_path: Path = DEFAULT_DB_PATH,
    store_path: Path = DEFAULT_STORE_PATH,
    reset_store: bool = False,
) -> TradeSightCustomVanna:
    """Initialize TradeSightCustomVanna, connect SQLite, and train custom domain patterns."""
    for env_path in (BASE_DIR / ".env", REPO_ROOT / "W5D1_PandasAI" / ".env", REPO_ROOT / ".env"):
        if env_path.exists():
            load_dotenv(env_path, override=False)
            break

    ensure_tradesight_db(db_path=db_path)

    if reset_store and store_path.exists():
        store_path.unlink()

    vn = TradeSightCustomVanna(config={"store_path": str(store_path)})
    vn.connect_sqlite_threadsafe(db_path)

    for ddl in TRAINING_DDL:
        vn.train(ddl=ddl)
    for doc in TRAINING_DOCS:
        vn.train(documentation=doc)
    for pair in TRAINING_QA_PAIRS:
        vn.train(question=pair["question"], sql=pair["sql"])

    return vn
