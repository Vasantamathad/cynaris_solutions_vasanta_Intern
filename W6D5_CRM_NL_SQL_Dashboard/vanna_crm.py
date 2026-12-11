"""
Vanna NL-to-SQL service for W6D5 CRM Data Analytics (`indian_crm.db`).

Trains `IndianCRMVanna(VannaBase)` on CRM Star Schema DDLs, domain rules, and
5 curated CRM Q&A pairs, generates read-only SQLite queries, and recommends
dashboard visualizations (`kpi_card`, `funnel_bar`, `line`, `pie`, `table`).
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

from crm_db_setup import DEFAULT_DB_PATH, ensure_crm_databases

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
DEFAULT_STORE_PATH = BASE_DIR / "data" / "vanna_crm_store.json"

TRAINING_DDL: list[str] = [
    """
    CREATE TABLE crm_reps (
        rep_id TEXT PRIMARY KEY,
        rep_name TEXT NOT NULL,
        region TEXT NOT NULL,
        segment_pod TEXT NOT NULL,
        annual_quota_inr REAL NOT NULL
    );
    """.strip(),
    """
    CREATE TABLE crm_accounts (
        account_id TEXT PRIMARY KEY,
        account_name TEXT NOT NULL,
        industry TEXT NOT NULL,
        segment TEXT NOT NULL,
        region TEXT NOT NULL,
        city TEXT NOT NULL,
        employee_count INTEGER NOT NULL
    );
    """.strip(),
    """
    CREATE TABLE crm_deals (
        deal_id TEXT PRIMARY KEY,
        account_id TEXT NOT NULL,
        rep_id TEXT NOT NULL,
        deal_name TEXT NOT NULL,
        stage TEXT NOT NULL,
        lead_source TEXT NOT NULL,
        deal_value_inr REAL NOT NULL,
        win_probability_pct INTEGER NOT NULL,
        created_date TEXT NOT NULL,
        closed_date TEXT,
        sales_cycle_days INTEGER,
        loss_reason TEXT NOT NULL
    );
    """.strip(),
    """
    CREATE TABLE crm_activities (
        activity_id TEXT PRIMARY KEY,
        deal_id TEXT NOT NULL,
        rep_id TEXT NOT NULL,
        activity_type TEXT NOT NULL,
        activity_date TEXT NOT NULL,
        outcome TEXT NOT NULL,
        duration_mins INTEGER NOT NULL
    );
    """.strip(),
    """
    CREATE VIEW vw_crm_pipeline_kpis AS
    SELECT total_deals, open_pipeline_inr_cr, closed_won_inr_cr, win_rate_pct, avg_sales_cycle_days
    FROM crm_deals;
    """.strip(),
]

TRAINING_DOCS: list[str] = [
    (
        "CRM Deal Monetary Units: Express deal values in INR Crores (`SUM(deal_value_inr) / 10000000.0`) "
        "or INR Lakhs (`SUM(deal_value_inr) / 100000.0`)."
    ),
    (
        "Win Rate Formula: Divide `Closed Won` deals by all closed deals "
        "(`stage IN ('Closed Won', 'Closed Lost')`), excluding open pipeline stages."
    ),
    (
        "Weighted Open Pipeline: Filter `stage NOT IN ('Closed Won', 'Closed Lost')` and sum "
        "`deal_value_inr * (win_probability_pct / 100.0)`."
    ),
    (
        "Rep Quota Attainment %: Join `crm_deals` with `crm_reps` on `rep_id` and compute "
        "`SUM(CASE WHEN stage = 'Closed Won' THEN deal_value_inr ELSE 0 END) * 100.0 / r.annual_quota_inr`."
    ),
]

# 5 foundational CRM Q&A training pairs.
TRAINING_QA_PAIRS: list[dict[str, str]] = [
    {
        "question": "Show headline CRM KPIs: total deals, open pipeline in Cr, closed-won revenue in Cr, win rate %, and avg sales cycle days.",
        "sql": "SELECT * FROM vw_crm_pipeline_kpis;",
    },
    {
        "question": "Show deal count and total value in INR crores by pipeline stage.",
        "sql": (
            "SELECT stage, COUNT(*) AS deals, "
            "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS deal_value_inr_cr, "
            "ROUND(CAST(SUM(deal_value_inr * win_probability_pct / 100.0) / 10000000.0 AS NUMERIC), 2) AS weighted_value_inr_cr "
            "FROM crm_deals "
            "GROUP BY stage "
            "ORDER BY deal_value_inr_cr DESC;"
        ),
    },
    {
        "question": "Compare lead sources by total deals, closed-won revenue in Cr, and win rate percentage.",
        "sql": (
            "SELECT lead_source, COUNT(*) AS total_deals, "
            "ROUND(CAST(SUM(CASE WHEN stage = 'Closed Won' THEN deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr, "
            "ROUND(CAST(SUM(CASE WHEN stage = 'Closed Won' THEN 100.0 ELSE 0.0 END) / "
            "NULLIF(SUM(CASE WHEN stage IN ('Closed Won', 'Closed Lost') THEN 1.0 ELSE 0.0 END), 0) AS NUMERIC), 2) AS win_rate_pct "
            "FROM crm_deals "
            "GROUP BY lead_source "
            "ORDER BY won_revenue_inr_cr DESC;"
        ),
    },
    {
        "question": "Which top 5 sales reps achieved the highest quota attainment percentage?",
        "sql": (
            "SELECT r.rep_name, r.segment_pod, r.region, "
            "ROUND(CAST(r.annual_quota_inr / 10000000.0 AS NUMERIC), 2) AS quota_inr_cr, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_inr_cr, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) * 100.0 / r.annual_quota_inr AS NUMERIC), 2) AS quota_attainment_pct "
            "FROM crm_reps AS r "
            "LEFT JOIN crm_deals AS d ON r.rep_id = d.rep_id "
            "GROUP BY r.rep_id, r.rep_name, r.segment_pod, r.region, r.annual_quota_inr "
            "ORDER BY quota_attainment_pct DESC LIMIT 5;"
        ),
    },
    {
        "question": "Show monthly closed-won deal count and revenue in INR crores ordered chronologically.",
        "sql": (
            "SELECT SUBSTR(closed_date, 1, 7) AS closed_month, COUNT(*) AS won_deals, "
            "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr "
            "FROM crm_deals "
            "WHERE stage = 'Closed Won' AND closed_date IS NOT NULL "
            "GROUP BY closed_month "
            "ORDER BY closed_month ASC;"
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


def recommend_crm_chart(question: str, df: pd.DataFrame) -> tuple[str, str]:
    """Recommend chart visualization type and executive takeaway for CRM results."""
    q = question.lower()
    cols = [str(c).lower() for c in df.columns]

    if len(df) == 1:
        chart = "kpi_card"
    elif any("month" in c or "quarter" in c for c in cols):
        chart = "line"
    elif ("loss reason" in q or "lead source" in q or "share" in q) and len(df) <= 8:
        chart = "pie"
    elif len(df) <= 10 and len(cols) <= 4:
        chart = "funnel_bar"
    else:
        chart = "table"

    if df.empty:
        takeaway = "No matching CRM records found."
    elif len(df) == 1:
        metrics = ", ".join(f"{col}={df.iloc[0][col]}" for col in df.columns[:4])
        takeaway = f"CRM KPI summary: {metrics}."
    else:
        top = df.iloc[0]
        takeaway = f"Returned {len(df)} row(s) (`{chart}`); top item: {df.columns[0]}='{top.iloc[0]}' ({df.columns[-1]}={top.iloc[-1]})."

    return chart, takeaway


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def synthesize_crm_sql(question: str, similar_pairs: list[dict[str, str]] | None = None) -> str:
    """Deterministic CRM SQL synthesizer backed by trained CRM Q&A pairs."""
    q = question.lower()

    if "industry" in q and ("won revenue" in q or "win rate" in q):
        return (
            "SELECT a.industry, COUNT(d.deal_id) AS total_deals, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN 100.0 ELSE 0.0 END) / "
            "NULLIF(SUM(CASE WHEN d.stage IN ('Closed Won', 'Closed Lost') THEN 1.0 ELSE 0.0 END), 0) AS NUMERIC), 2) AS win_rate_pct "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "GROUP BY a.industry "
            "ORDER BY won_revenue_inr_cr DESC;"
        )

    if "segment" in q and ("sales cycle" in q or "average deal size" in q or "avg deal" in q):
        return (
            "SELECT a.segment, COUNT(d.deal_id) AS deals, "
            "ROUND(CAST(AVG(d.deal_value_inr) / 100000.0 AS NUMERIC), 2) AS avg_deal_inr_lakhs, "
            "ROUND(CAST(AVG(d.sales_cycle_days) AS NUMERIC), 1) AS avg_sales_cycle_days "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "GROUP BY a.segment "
            "ORDER BY avg_deal_inr_lakhs DESC;"
        )

    if "loss reason" in q or "closed lost" in q:
        return (
            "SELECT loss_reason, COUNT(*) AS lost_deals, "
            "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS lost_revenue_inr_cr "
            "FROM crm_deals "
            "WHERE stage = 'Closed Lost' "
            "GROUP BY loss_reason "
            "ORDER BY lost_revenue_inr_cr DESC;"
        )

    if "region" in q and ("open pipeline" in q or "weighted pipeline" in q):
        return (
            "SELECT a.region, COUNT(d.deal_id) AS open_deals, "
            "ROUND(CAST(SUM(d.deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS open_pipeline_inr_cr, "
            "ROUND(CAST(SUM(d.deal_value_inr * d.win_probability_pct / 100.0) / 10000000.0 AS NUMERIC), 2) AS weighted_pipeline_inr_cr "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "WHERE d.stage NOT IN ('Closed Won', 'Closed Lost') "
            "GROUP BY a.region "
            "ORDER BY weighted_pipeline_inr_cr DESC;"
        )

    if "top 5" in q and ("city" in q or "cities" in q):
        return (
            "SELECT a.city, COUNT(d.deal_id) AS deals, "
            "ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "GROUP BY a.city "
            "ORDER BY won_revenue_inr_cr DESC LIMIT 5;"
        )

    if "negotiation" in q and ("top 5" in q or "largest open" in q or "deals" in q):
        return (
            "SELECT d.deal_id, a.account_name, r.rep_name, "
            "ROUND(CAST(d.deal_value_inr / 100000.0 AS NUMERIC), 2) AS deal_value_inr_lakhs, "
            "d.created_date "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "JOIN crm_reps AS r ON d.rep_id = r.rep_id "
            "WHERE d.stage = 'Negotiation' "
            "ORDER BY d.deal_value_inr DESC LIMIT 5;"
        )

    if "activity type" in q or ("activities" in q and "duration" in q):
        return (
            "SELECT activity_type, COUNT(*) AS total_activities, "
            "ROUND(CAST(AVG(CASE WHEN outcome = 'Completed' THEN 100.0 ELSE 0.0 END) AS NUMERIC), 2) AS completion_rate_pct, "
            "ROUND(CAST(AVG(duration_mins) AS NUMERIC), 1) AS avg_duration_mins "
            "FROM crm_activities "
            "GROUP BY activity_type "
            "ORDER BY total_activities DESC;"
        )

    if "top 5" in q and ("accounts" in q or "enterprise" in q):
        return (
            "SELECT a.account_name, a.industry, a.city, COUNT(d.deal_id) AS deals, "
            "ROUND(CAST(SUM(d.deal_value_inr) / 100000.0 AS NUMERIC), 2) AS total_value_inr_lakhs "
            "FROM crm_deals AS d "
            "JOIN crm_accounts AS a ON d.account_id = a.account_id "
            "WHERE d.stage = 'Closed Won' "
            "GROUP BY a.account_id, a.account_name, a.industry, a.city "
            "ORDER BY total_value_inr_lakhs DESC LIMIT 5;"
        )

    if "quarterly" in q and ("won" in q or "revenue" in q):
        return (
            "SELECT SUBSTR(closed_date, 1, 4) || '-Q' || "
            "((CAST(SUBSTR(closed_date, 6, 2) AS INTEGER) - 1) / 3 + 1) AS closed_quarter, "
            "COUNT(*) AS won_deals, "
            "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr "
            "FROM crm_deals "
            "WHERE stage = 'Closed Won' AND closed_date IS NOT NULL "
            "GROUP BY closed_quarter "
            "ORDER BY closed_quarter ASC;"
        )

    if "rep" in q and ("activity" in q or "activities" in q or "touches" in q):
        return (
            "SELECT r.rep_name, r.region, COUNT(act.activity_id) AS completed_activities, "
            "ROUND(CAST(AVG(act.duration_mins) AS NUMERIC), 1) AS avg_call_mins "
            "FROM crm_reps AS r "
            "JOIN crm_activities AS act ON r.rep_id = act.rep_id "
            "WHERE act.outcome = 'Completed' "
            "GROUP BY r.rep_id, r.rep_name, r.region "
            "ORDER BY completed_activities DESC LIMIT 5;"
        )

    if similar_pairs:
        return similar_pairs[0]["sql"]

    return "SELECT * FROM vw_crm_pipeline_kpis;"


class IndianCRMVanna(VannaBase):
    """VannaBase subclass trained on Indian B2B CRM Star Schema."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config=config)
        cfg = config or {}
        self.store_path = Path(cfg.get("store_path", DEFAULT_STORE_PATH))
        self.model_name = str(cfg.get("model", os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        self.last_generation_mode = "Vanna CRM RAG + SQL Synthesizer"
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
        """Generate SQL via OpenAI if valid key exists, else Vanna CRM RAG fallback."""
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
                    self.last_generation_mode = f"Vanna CRM + OpenAI ({self.model_name})"
                    return content
            except Exception as exc:  # pragma: no cover
                logging.getLogger("w6d5_crm").warning(
                    "OpenAI generation unavailable (%s); using Vanna CRM fallback.", exc
                )

        self.last_generation_mode = "Vanna CRM RAG + SQL Synthesizer"
        return synthesize_crm_sql(user_question, similar_pairs=similar)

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


def create_crm_trained_vanna(
    db_path: Path = DEFAULT_DB_PATH,
    store_path: Path = DEFAULT_STORE_PATH,
    reset_store: bool = False,
) -> IndianCRMVanna:
    """Initialize IndianCRMVanna, connect SQLite, and train 5 CRM Q&A pairs + DDLs."""
    for env_path in (BASE_DIR / ".env", REPO_ROOT / "W5D1_PandasAI" / ".env", REPO_ROOT / ".env"):
        if env_path.exists():
            load_dotenv(env_path, override=False)
            break

    ensure_crm_databases(db_path=db_path)

    if reset_store and store_path.exists():
        store_path.unlink()

    vn = IndianCRMVanna(config={"store_path": str(store_path)})
    vn.connect_sqlite_threadsafe(db_path)

    for ddl in TRAINING_DDL:
        vn.train(ddl=ddl)
    for doc in TRAINING_DOCS:
        vn.train(documentation=doc)
    for pair in TRAINING_QA_PAIRS:
        vn.train(question=pair["question"], sql=pair["sql"])

    return vn
