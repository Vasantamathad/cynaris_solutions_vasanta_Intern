"""
Vanna NL-to-SQL & Superset Executive Reporting engine for W6D4.

Connects `TradeSightExecVanna(VannaBase)` to `tradesight_exec.db`, trains on
5 executive BI Q&A pairs + Star Schema DDLs/views + executive glossary docs,
recommends Superset chart visualizations (`big_number`, `bar`, `line`, `pie`, `table`),
and enforces read-only SQL validation.
"""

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

from db_setup import DEFAULT_DB_PATH, ensure_exec_databases

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
DEFAULT_STORE_PATH = BASE_DIR / "data" / "vanna_exec_store.json"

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
        region TEXT NOT NULL,
        client_tier TEXT NOT NULL,
        payment_terms TEXT NOT NULL,
        credit_limit_usd REAL NOT NULL,
        reliability_score_pct REAL NOT NULL
    );
    """.strip(),
    """
    CREATE TABLE dim_products (
        product_id TEXT PRIMARY KEY,
        product_name TEXT NOT NULL,
        category TEXT NOT NULL,
        export_incentive_rate REAL NOT NULL,
        requires_special_license INTEGER NOT NULL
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
        order_value_inr_realized REAL NOT NULL,
        fx_gain_loss_inr REAL NOT NULL,
        fx_exposure_tier TEXT NOT NULL,
        shipping_mode TEXT NOT NULL,
        origin_port TEXT NOT NULL,
        destination_country TEXT NOT NULL,
        transit_days INTEGER,
        shipment_status TEXT NOT NULL,
        compliance_status TEXT NOT NULL,
        compliance_delay_days INTEGER NOT NULL,
        gross_profit_inr REAL NOT NULL,
        profit_margin_pct REAL NOT NULL,
        margin_tier TEXT NOT NULL
    );
    """.strip(),
    """
    CREATE VIEW vw_c_suite_kpis AS
    SELECT total_orders, realized_revenue_inr_cr, gross_profit_inr_cr,
           avg_margin_pct, net_fx_impact_inr_lakhs, on_time_delivery_pct
    FROM fct_export_orders;
    """.strip(),
]

TRAINING_DOCS: list[str] = [
    (
        "Executive Reporting Units: Express portfolio revenue and gross profit in INR Crores "
        "(`SUM(col) / 10000000.0`) and FX variance in INR Lakhs (`SUM(fx_gain_loss_inr) / 100000.0`)."
    ),
    (
        "Superset Chart Pairing: Use single-row KPI views (`vw_c_suite_kpis`) for Big Number cards, "
        "monthly/quarterly series for Line charts, 3-8 categories for Bar/Pie charts, and operational matrices for Table charts."
    ),
    (
        "Export Incentive Formula: Compute RoDTEP/Drawback incentive benefit using "
        "`o.order_value_inr_realized * p.export_incentive_rate` joined to `dim_products`."
    ),
    (
        "Operational Risk: `compliance_status = 'Exception Flagged'` indicates customs/regulatory exceptions; "
        "`shipment_status = 'Delivered On-Time'` over non-null `actual_delivery_date` gives on-time SLA %."
    ),
]

TRAINING_QA_PAIRS: list[dict[str, str]] = [
    {
        "question": "Show the headline C-suite KPI summary of total orders, realized revenue in Cr, gross profit in Cr, margin %, and net FX impact in Lakhs.",
        "sql": "SELECT * FROM vw_c_suite_kpis;",
    },
    {
        "question": "Which product categories generate the highest realized revenue and gross profit in INR crores?",
        "sql": (
            "SELECT product_category, orders, realized_revenue_inr_cr, gross_profit_inr_cr, avg_margin_pct "
            "FROM vw_category_executive "
            "ORDER BY realized_revenue_inr_cr DESC;"
        ),
    },
    {
        "question": "Show monthly realized revenue and gross profit in INR crores ordered chronologically.",
        "sql": (
            "SELECT SUBSTR(CAST(order_date AS TEXT), 1, 7) AS order_month, "
            "COUNT(order_id) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr "
            "FROM fct_export_orders "
            "GROUP BY order_month "
            "ORDER BY order_month ASC;"
        ),
    },
    {
        "question": "Compare settlement currency realized revenue in Cr and net FX gain or loss in Lakhs.",
        "sql": (
            "SELECT settlement_currency, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_inr_lakhs "
            "FROM fct_export_orders "
            "GROUP BY settlement_currency "
            "ORDER BY realized_revenue_inr_cr DESC;"
        ),
    },
    {
        "question": "Summarize compliance exception rate % and average transit days by Indian origin port.",
        "sql": (
            "SELECT origin_port, COUNT(*) AS orders, "
            "ROUND(CAST(AVG(transit_days) AS NUMERIC), 2) AS avg_transit_days, "
            "ROUND(CAST(AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END) AS NUMERIC), 2) "
            "AS compliance_exception_pct "
            "FROM fct_export_orders "
            "GROUP BY origin_port "
            "ORDER BY compliance_exception_pct DESC;"
        ),
    },
]

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|ATTACH|DETACH|CREATE|REPLACE|TRUNCATE|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


def validate_read_only_sql(sql: str) -> str:
    """Validate that SQL is a single read-only SELECT or WITH query."""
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


def recommend_superset_chart(question: str, df: pd.DataFrame) -> tuple[str, str]:
    """Recommend the best Apache Superset chart type and build an executive takeaway."""
    q = question.lower()
    cols = [str(c).lower() for c in df.columns]

    if len(df) == 1:
        chart_type = "big_number"
    elif any("month" in c or "year" in c or "quarter" in c for c in cols):
        chart_type = "line"
    elif ("share" in q or "currency" in q) and len(df) <= 12 and len(cols) <= 4:
        chart_type = "pie"
    elif len(df) <= 10 and len(cols) <= 4 and not any("risk" in c or "flag" in c for c in cols):
        chart_type = "bar"
    else:
        chart_type = "table"

    if df.empty:
        takeaway = "No matching records returned."
    elif len(df) == 1:
        summary_pairs = ", ".join(f"{col}={df.iloc[0][col]}" for col in df.columns[:4])
        takeaway = f"Headline KPI snapshot: {summary_pairs}."
    else:
        first_row = df.iloc[0]
        lead_dim = f"{df.columns[0]}='{first_row.iloc[0]}'"
        lead_metric = f"{df.columns[-1]}={first_row.iloc[-1]}" if len(df.columns) > 1 else ""
        takeaway = f"Returned {len(df)} row(s) (Superset `{chart_type}`); top record: {lead_dim} ({lead_metric})."

    return chart_type, takeaway


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def synthesize_executive_sql(question: str, similar_pairs: list[dict[str, str]] | None = None) -> str:
    """Deterministic Executive Reporting SQL synthesizer backed by Vanna RAG pairs."""
    q = question.lower()

    if "client tier" in q and "profit" in q:
        return (
            "SELECT c.client_tier, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(o.gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr, "
            "ROUND(CAST(AVG(o.profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.client_tier "
            "ORDER BY gross_profit_inr_cr DESC;"
        )

    if "region" in q and ("revenue" in q or "on-time" in q or "margin" in q):
        return (
            "SELECT c.region AS customer_region, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(AVG(o.profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.region "
            "ORDER BY realized_revenue_inr_cr DESC;"
        )

    if "top 5 destination countr" in q and "share" in q:
        return (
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
        )

    if "quarterly" in q or "quarter" in q:
        return (
            "SELECT SUBSTR(order_date, 1, 4) || '-Q' || "
            "((CAST(SUBSTR(order_date, 6, 2) AS INTEGER) - 1) / 3 + 1) AS order_quarter, "
            "COUNT(order_id) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr "
            "FROM fct_export_orders "
            "GROUP BY order_quarter "
            "ORDER BY order_quarter ASC;"
        )

    if ("fx exposure tier" in q or "volatility" in q) and "fx" in q:
        return (
            "SELECT fx_exposure_tier, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_inr_lakhs, "
            "ROUND(CAST(AVG(ABS(fx_drift_pct)) AS NUMERIC), 3) AS avg_abs_drift_pct "
            "FROM fct_export_orders "
            "GROUP BY fx_exposure_tier "
            "ORDER BY net_fx_inr_lakhs ASC;"
        )

    if "incentive" in q or "rodtep" in q:
        return (
            "SELECT p.category AS product_category, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(o.order_value_inr_realized * p.export_incentive_rate) / 100000.0 AS NUMERIC), 2) "
            "AS est_incentive_inr_lakhs "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.category "
            "ORDER BY est_incentive_inr_lakhs DESC;"
        )

    if "port" in q and "shipping mode" in q:
        return (
            "SELECT origin_port, shipping_mode, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS revenue_inr_cr, "
            "ROUND(CAST(AVG(transit_days) AS NUMERIC), 2) AS avg_transit_days, "
            "ROUND(CAST(AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END) AS NUMERIC), 2) "
            "AS compliance_exception_pct "
            "FROM fct_export_orders "
            "GROUP BY origin_port, shipping_mode "
            "ORDER BY origin_port ASC, orders DESC;"
        )

    if "top 5 customer" in q or "key account" in q:
        return (
            "SELECT c.company_name, c.client_tier, COUNT(o.order_id) AS orders, "
            "ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(SUM(o.gross_profit_inr) / 100000.0 AS NUMERIC), 2) AS gross_profit_inr_lakhs "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.company_name, c.client_tier "
            "ORDER BY realized_revenue_inr_cr DESC LIMIT 5;"
        )

    if "compliance risk level" in q or "customs handling" in q:
        return (
            "SELECT compliance_risk_level, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(customs_handling_inr) / 100000.0 AS NUMERIC), 2) AS customs_cost_inr_lakhs, "
            "ROUND(CAST(AVG(compliance_delay_days) AS NUMERIC), 2) AS avg_compliance_delay_days "
            "FROM fct_export_orders "
            "GROUP BY compliance_risk_level "
            "ORDER BY avg_compliance_delay_days DESC;"
        )

    if "margin tier" in q or "compressed margin" in q:
        return (
            "SELECT margin_tier, COUNT(*) AS orders, "
            "ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, "
            "ROUND(CAST(AVG(profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct "
            "FROM fct_export_orders "
            "GROUP BY margin_tier "
            "ORDER BY avg_margin_pct DESC;"
        )

    if similar_pairs:
        return similar_pairs[0]["sql"]

    return "SELECT * FROM vw_c_suite_kpis;"


class TradeSightExecVanna(VannaBase):
    """Executive Reporting VannaBase subclass connected to TradeSight SQLite."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config=config)
        cfg = config or {}
        self.store_path = Path(cfg.get("store_path", DEFAULT_STORE_PATH))
        self.model_name = str(cfg.get("model", os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        self.last_generation_mode = "Vanna Exec RAG + Superset SQL Synthesizer"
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
        """Connect Vanna to SQLite and bind a thread-safe per-query runner."""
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
        """Synthesize executive SQL via OpenAI if configured, else Vanna RAG fallback."""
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
                    max_tokens=400,
                )
                content = (response.choices[0].message.content or "").strip()
                if content:
                    self.last_generation_mode = f"Vanna Exec + OpenAI ({self.model_name})"
                    return content
            except Exception as exc:  # pragma: no cover
                logging.getLogger("w6d4_vanna").warning(
                    "OpenAI generation unavailable (%s); using Vanna Exec fallback.", exc
                )

        self.last_generation_mode = "Vanna Exec RAG + Superset SQL Synthesizer"
        return synthesize_executive_sql(user_question, similar_pairs=similar)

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


def create_exec_trained_vanna(
    db_path: Path = DEFAULT_DB_PATH,
    store_path: Path = DEFAULT_STORE_PATH,
    reset_store: bool = False,
) -> TradeSightExecVanna:
    """Initialize TradeSightExecVanna, connect to SQLite, and train 5 Q&A pairs + DDLs."""
    for env_path in (BASE_DIR / ".env", REPO_ROOT / "W5D1_PandasAI" / ".env", REPO_ROOT / ".env"):
        if env_path.exists():
            load_dotenv(env_path, override=False)
            break

    ensure_exec_databases(db_path=db_path)

    if reset_store and store_path.exists():
        store_path.unlink()

    vn = TradeSightExecVanna(config={"store_path": str(store_path)})
    vn.connect_sqlite_threadsafe(db_path)

    for ddl in TRAINING_DDL:
        vn.train(ddl=ddl)
    for doc in TRAINING_DOCS:
        vn.train(documentation=doc)
    for pair in TRAINING_QA_PAIRS:
        vn.train(question=pair["question"], sql=pair["sql"])

    return vn
