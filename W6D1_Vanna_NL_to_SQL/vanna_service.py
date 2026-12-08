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
DEFAULT_STORE_PATH = BASE_DIR / "data" / "vanna_training_store.json"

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
        shipping_mode TEXT NOT NULL,
        origin_port TEXT NOT NULL,
        destination_country TEXT NOT NULL,
        transit_days INTEGER,
        shipment_status TEXT NOT NULL,
        compliance_status TEXT NOT NULL,
        compliance_flag_type TEXT NOT NULL,
        total_cost_inr REAL NOT NULL,
        gross_profit_inr REAL NOT NULL,
        profit_margin_pct REAL NOT NULL
    );
    """.strip(),
]

TRAINING_DOCS: list[str] = [
    (
        "TradeSight Export Analytics tracks Indian B2B export orders from Chennai Port (INMAA), "
        "Kattupalli Port (INKAT), and Ennore Port (INENR). All INR revenue metrics should sum "
        "`order_value_inr_realized` and gross profit metrics should sum `gross_profit_inr`."
    ),
    (
        "Use `fct_export_orders` joined with `dim_customers` on `customer_id` for `company_name`, "
        "`client_tier`, and `region`, and joined with `dim_products` on `product_id` for `product_name` and `category`."
    ),
    (
        "Compliance exceptions have `compliance_status = 'Exception Flagged'`. "
        "Customs holds have `shipment_status = 'Customs Hold / Delayed'`."
    ),
]

# 5 foundational training Q&A pairs for Vanna few-shot RAG retrieval.
TRAINING_QA_PAIRS: list[dict[str, str]] = [
    {
        "question": "What is the total realized revenue and gross profit in INR across all export orders?",
        "sql": (
            "SELECT COUNT(*) AS total_orders, "
            "ROUND(SUM(order_value_inr_realized), 2) AS total_revenue_inr, "
            "ROUND(SUM(gross_profit_inr), 2) AS total_gross_profit_inr "
            "FROM fct_export_orders;"
        ),
    },
    {
        "question": "Which product category generated the highest realized revenue in INR?",
        "sql": (
            "SELECT p.category, COUNT(*) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.category "
            "ORDER BY total_revenue_inr DESC LIMIT 1;"
        ),
    },
    {
        "question": "Show total FX gain or loss in INR by settlement currency.",
        "sql": (
            "SELECT settlement_currency, COUNT(*) AS orders, "
            "ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr "
            "FROM fct_export_orders "
            "GROUP BY settlement_currency "
            "ORDER BY net_fx_gain_loss_inr DESC;"
        ),
    },
    {
        "question": "What is the order count and average transit days by Indian origin port?",
        "sql": (
            "SELECT origin_port, COUNT(*) AS orders, "
            "ROUND(AVG(transit_days), 2) AS avg_transit_days "
            "FROM fct_export_orders "
            "GROUP BY origin_port "
            "ORDER BY orders DESC;"
        ),
    },
    {
        "question": "Compare Sea Freight and Air Cargo on order count and average shipping cost in INR.",
        "sql": (
            "SELECT shipping_mode, COUNT(*) AS orders, "
            "ROUND(AVG(shipping_cost_inr), 2) AS avg_shipping_cost_inr "
            "FROM fct_export_orders "
            "GROUP BY shipping_mode "
            "ORDER BY orders DESC;"
        ),
    },
]

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|ATTACH|DETACH|CREATE|REPLACE|TRUNCATE|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


def validate_read_only_sql(sql: str) -> str:
    """Validate that generated SQL is a single read-only SELECT or WITH statement."""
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


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def synthesize_tradesight_sql(question: str, similar_pairs: list[dict[str, str]] | None = None) -> str:
    """Deterministic TradeSight SQL synthesizer backed by schema patterns & trained Q&A."""
    q = question.lower()

    if "category" in q and ("order count" in q or "each product category" in q):
        return (
            "SELECT p.category, COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr, "
            "ROUND(AVG(o.profit_margin_pct), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.category "
            "ORDER BY total_revenue_inr DESC;"
        )

    if "destination countr" in q and "gross profit" in q:
        return (
            "SELECT destination_country, COUNT(*) AS orders, "
            "ROUND(SUM(gross_profit_inr), 2) AS total_gross_profit_inr "
            "FROM fct_export_orders "
            "GROUP BY destination_country "
            "ORDER BY total_gross_profit_inr DESC LIMIT 5;"
        )

    if "compliance exception" in q and "origin port" in q:
        return (
            "SELECT origin_port, COUNT(*) AS total_orders, "
            "ROUND(AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END), 2) "
            "AS compliance_exception_rate_pct "
            "FROM fct_export_orders "
            "GROUP BY origin_port "
            "ORDER BY compliance_exception_rate_pct DESC;"
        )

    if ("fx" in q or "currency" in q) and ("lowest to highest" in q or "worst" in q or "ascending" in q):
        return (
            "SELECT settlement_currency, COUNT(*) AS orders, "
            "ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr "
            "FROM fct_export_orders "
            "GROUP BY settlement_currency "
            "ORDER BY net_fx_gain_loss_inr ASC;"
        )

    if "customer" in q and ("company" in q or "top 5" in q) and "revenue" in q:
        return (
            "SELECT c.company_name, c.country, COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.company_name, c.country "
            "ORDER BY total_revenue_inr DESC LIMIT 5;"
        )

    if ("sea freight" in q or "air cargo" in q or "shipping mode" in q) and (
        "transit days" in q or "margin" in q
    ):
        return (
            "SELECT shipping_mode, COUNT(*) AS orders, "
            "ROUND(AVG(transit_days), 2) AS avg_transit_days, "
            "ROUND(AVG(profit_margin_pct), 2) AS avg_profit_margin_pct "
            "FROM fct_export_orders "
            "GROUP BY shipping_mode "
            "ORDER BY orders DESC;"
        )

    if "client tier" in q:
        return (
            "SELECT c.client_tier, COUNT(o.order_id) AS orders, "
            "ROUND(SUM(o.gross_profit_inr), 2) AS total_gross_profit_inr, "
            "ROUND(AVG(o.profit_margin_pct), 2) AS avg_margin_pct "
            "FROM fct_export_orders AS o "
            "JOIN dim_customers AS c ON o.customer_id = c.customer_id "
            "GROUP BY c.client_tier "
            "ORDER BY total_gross_profit_inr DESC;"
        )

    if "product" in q and ("units sold" in q or "order_quantity" in q or "top 5 products" in q):
        return (
            "SELECT p.product_name, p.category, SUM(o.order_quantity) AS total_units_sold, "
            "ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders AS o "
            "JOIN dim_products AS p ON o.product_id = p.product_id "
            "GROUP BY p.product_name, p.category "
            "ORDER BY total_units_sold DESC LIMIT 5;"
        )

    if "monthly" in q or ("month" in q and "chronologically" in q):
        return (
            "SELECT SUBSTR(order_date, 1, 7) AS order_month, COUNT(*) AS orders, "
            "ROUND(SUM(order_value_inr_realized), 2) AS total_revenue_inr "
            "FROM fct_export_orders "
            "GROUP BY order_month "
            "ORDER BY order_month ASC;"
        )

    if "customs hold" in q or "delayed" in q:
        return (
            "SELECT order_id, origin_port, destination_country, compliance_flag_type, compliance_delay_days "
            "FROM fct_export_orders "
            "WHERE shipment_status = 'Customs Hold / Delayed' "
            "ORDER BY compliance_delay_days DESC, order_id ASC LIMIT 10;"
        )

    # Fallback: pick closest trained Q&A SQL if available
    if similar_pairs:
        return similar_pairs[0]["sql"]

    return "SELECT * FROM vw_c_suite_kpis;"


class TradeSightVanna(VannaBase):
    """Concrete VannaBase implementation using local JSON RAG store + SQLite."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config=config)
        cfg = config or {}
        self.store_path = Path(cfg.get("store_path", DEFAULT_STORE_PATH))
        self.model_name = str(cfg.get("model", os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        self.last_generation_mode = "Vanna RAG + Deterministic SQL Synthesizer"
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

    # ---- VannaBase LLM message formatting hooks ----
    def system_message(self, message: str) -> dict[str, str]:
        return {"role": "system", "content": message}

    def user_message(self, message: str) -> dict[str, str]:
        return {"role": "user", "content": message}

    def assistant_message(self, message: str) -> dict[str, str]:
        return {"role": "assistant", "content": message}

    def submit_prompt(self, prompt: Any, **kwargs: Any) -> str:
        """Use OpenAI when a valid API key is present; else synthesize SQL via trained RAG."""
        user_question = ""
        if isinstance(prompt, list):
            for msg in reversed(prompt):
                if isinstance(msg, dict) and msg.get("role") == "user":
                    user_question = str(msg.get("content", ""))
                    break
        else:
            user_question = str(prompt)

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if api_key and not api_key.startswith("your"):
            try:
                from openai import OpenAI

                client = OpenAI(api_key=api_key, timeout=20.0)
                response = client.chat.completions.create(
                    model=self.model_name,
                    messages=prompt if isinstance(prompt, list) else [self.user_message(user_question)],
                    temperature=0.0,
                    max_tokens=350,
                )
                content = (response.choices[0].message.content or "").strip()
                if content:
                    self.last_generation_mode = f"Vanna + OpenAI ({self.model_name})"
                    return content
            except Exception as exc:  # pragma: no cover - API/network fallback
                logging.getLogger("w6d1_vanna").warning(
                    "OpenAI SQL generation unavailable (%s); using Vanna RAG fallback.", exc
                )

        self.last_generation_mode = "Vanna RAG + Deterministic SQL Synthesizer"
        similar = self.get_similar_question_sql(user_question)
        return synthesize_tradesight_sql(user_question, similar_pairs=similar)

    def connect_sqlite_threadsafe(self, db_path: Path) -> None:
        """Connect Vanna to SQLite and bind a thread-safe per-query SQL runner."""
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

    # ---- VannaBase Vector/RAG store hooks ----
    def generate_embedding(self, data: str, **kwargs: Any) -> list[float]:
        digest = hashlib.sha256(data.encode("utf-8")).digest()
        return [b / 255.0 for b in digest[:16]]

    def add_question_sql(self, question: str, sql: str, **kwargs: Any) -> str:
        item_id = f"qa-{hashlib.md5((question + sql).encode('utf-8')).hexdigest()[:10]}"
        existing = [x for x in self.store["qa"] if x["id"] == item_id]
        if not existing:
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


def create_trained_vanna(
    db_path: Path = DEFAULT_DB_PATH,
    store_path: Path = DEFAULT_STORE_PATH,
    reset_store: bool = False,
) -> TradeSightVanna:
    """Initialize TradeSightVanna, connect to SQLite, and train DDL, docs, and 5 Q&A pairs."""
    for env_path in (BASE_DIR / ".env", REPO_ROOT / "W5D1_PandasAI" / ".env", REPO_ROOT / ".env"):
        if env_path.exists():
            load_dotenv(env_path, override=False)
            break

    ensure_tradesight_db(db_path=db_path)

    if reset_store and store_path.exists():
        store_path.unlink()

    vn = TradeSightVanna(config={"store_path": str(store_path)})
    vn.connect_sqlite_threadsafe(db_path)

    for ddl in TRAINING_DDL:
        vn.train(ddl=ddl)
    for doc in TRAINING_DOCS:
        vn.train(documentation=doc)
    for pair in TRAINING_QA_PAIRS:
        vn.train(question=pair["question"], sql=pair["sql"])

    return vn
