"""Vanna-backed, read-only SQL analyst for the TradeSight export database."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Protocol

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

logger = logging.getLogger(__name__)

ALLOWED_TABLES = frozenset(
    {"dim_countries", "dim_customers", "dim_products", "fct_export_orders"}
)
MAX_ROWS = 500

TRAINING_PAIRS = (
    (
        "What are the top destination countries by realized revenue?",
        """
        SELECT destination_country,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        GROUP BY destination_country
        ORDER BY realized_revenue_inr DESC
        LIMIT 10
        """,
    ),
    (
        "Which five customers generated the most gross profit?",
        """
        SELECT c.company_name,
               ROUND(SUM(o.gross_profit_inr), 2) AS gross_profit_inr
        FROM fct_export_orders AS o
        JOIN dim_customers AS c ON c.customer_id = o.customer_id
        GROUP BY c.company_name
        ORDER BY gross_profit_inr DESC
        LIMIT 5
        """,
    ),
    (
        "Show monthly realized revenue for 2025.",
        """
        SELECT strftime('%Y-%m', order_date) AS order_month,
               ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr
        FROM fct_export_orders
        WHERE order_date >= '2025-01-01' AND order_date < '2026-01-01'
        GROUP BY order_month
        ORDER BY order_month
        """,
    ),
    (
        "What is the net foreign-exchange gain or loss by Indian origin port?",
        """
        SELECT origin_port,
               ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr
        FROM fct_export_orders
        GROUP BY origin_port
        ORDER BY net_fx_gain_loss_inr
        """,
    ),
    (
        "Compare on-time delivery rates across shipping modes.",
        """
        SELECT shipping_mode,
               ROUND(
                   100.0 * AVG(CASE WHEN is_delayed = 0 THEN 1.0 ELSE 0.0 END),
                   2
               ) AS on_time_delivery_pct
        FROM fct_export_orders
        GROUP BY shipping_mode
        ORDER BY on_time_delivery_pct DESC
        """,
    ),
)


class SQLGenerator(Protocol):
    """Produces SQL for a natural-language question."""

    def generate_sql(self, question: str) -> str: ...


class UnsafeQueryError(ValueError):
    """Raised when generated SQL is outside the read-only query policy."""


class SQLQueryExecutionError(RuntimeError):
    """Raised when validated SQL cannot be executed against the configured DB."""


class VannaConfigurationError(RuntimeError):
    """Raised when the Vanna SDK or its required configuration is unavailable."""


def _connect_readonly(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {path}")

    connection = sqlite3.connect(
        f"file:{path.as_posix()}?mode=ro",
        uri=True,
        timeout=5,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.enable_load_extension(False)
    return connection


def get_schema_ddl(database_path: str | Path) -> str:
    """Read the approved table definitions for Vanna's schema context."""
    with _connect_readonly(database_path) as connection:
        rows = connection.execute(
            """
            SELECT name, sql
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()

    tables = {row["name"]: row["sql"] for row in rows}
    missing = ALLOWED_TABLES - tables.keys()
    if missing:
        raise ValueError(
            f"Database is missing required TradeSight tables: {', '.join(sorted(missing))}."
        )
    return "\n\n".join(tables[name] for name in sorted(ALLOWED_TABLES))


def _cap_query_rows(query: exp.Query) -> exp.Query:
    limit = query.args.get("limit")
    if limit is None:
        return query.limit(MAX_ROWS + 1)

    limit_expression = limit.expression
    if not isinstance(limit_expression, exp.Literal) or not limit_expression.is_number:
        raise UnsafeQueryError("Generated SQL must use a numeric LIMIT.")

    try:
        requested_limit = int(limit_expression.this)
    except ValueError as exc:
        raise UnsafeQueryError("Generated SQL must use an integer LIMIT.") from exc

    if requested_limit > MAX_ROWS + 1:
        return query.limit(MAX_ROWS + 1)
    return query


def validate_read_only_sql(
    sql: str,
    allowed_tables: frozenset[str] = ALLOWED_TABLES,
) -> str:
    """Allow one bounded SELECT over approved tables; reject other SQL."""
    try:
        statements = sqlglot.parse(sql, read="sqlite")
    except ParseError as exc:
        raise UnsafeQueryError("Vanna generated SQL that could not be parsed.") from exc

    if len(statements) != 1 or statements[0] is None:
        raise UnsafeQueryError("Only one SQL statement is allowed.")

    query = statements[0]
    if not isinstance(query, exp.Query):
        raise UnsafeQueryError("Only read-only SELECT queries are allowed.")

    cte_names = {
        cte.alias_or_name.casefold()
        for cte in query.find_all(exp.CTE)
        if cte.alias_or_name
    }
    referenced_tables = {
        table.name.casefold()
        for table in query.find_all(exp.Table)
        if table.name
    }
    if not referenced_tables:
        raise UnsafeQueryError("The query must read from an approved dataset table.")

    disallowed_tables = referenced_tables - cte_names - {
        name.casefold() for name in allowed_tables
    }
    if disallowed_tables:
        raise UnsafeQueryError(
            "The query references tables outside the approved TradeSight dataset."
        )

    return _cap_query_rows(query).sql(dialect="sqlite")


def execute_read_only_sql(
    database_path: str | Path,
    sql: str,
) -> dict[str, object]:
    """Execute a validated query and return at most MAX_ROWS result rows."""
    safe_sql = validate_read_only_sql(sql)
    try:
        with _connect_readonly(database_path) as connection:
            cursor = connection.execute(safe_sql)
            fetched_rows = cursor.fetchmany(MAX_ROWS + 1)
            columns = [column[0] for column in cursor.description or ()]
    except sqlite3.Error as exc:
        logger.exception("Validated Vanna SQL failed against the configured database.")
        raise SQLQueryExecutionError(
            "The generated SQL could not be executed against the configured database."
        ) from exc

    truncated = len(fetched_rows) > MAX_ROWS
    rows = [dict(row) for row in fetched_rows[:MAX_ROWS]]
    return {
        "sql": safe_sql,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
    }


def analyze_question(
    question: str,
    database_path: str | Path,
    generator: SQLGenerator,
) -> dict[str, object]:
    """Generate SQL with Vanna and execute it through the read-only guard."""
    sql = generator.generate_sql(question)
    if not isinstance(sql, str) or not sql.strip():
        raise UnsafeQueryError("Vanna did not generate a SQL query.")
    return execute_read_only_sql(database_path, sql)


def _strip_sql_fences(sql_text: str) -> str:
    """Remove optional markdown SQL code fences returned by an LLM."""
    cleaned = sql_text.strip()
    match = re.search(r"```(?:sql)?\s*(.*?)```", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if match:
        cleaned = match.group(1).strip()
    return cleaned


class VannaSQLGenerator:
    """Configure Vanna 0.x with SQLite schema and five question-SQL examples."""

    def __init__(
        self,
        database_path: str | Path,
        api_key: str,
        model: str = "gpt-4o-mini",
        provider: str = "openai",
    ) -> None:
        if not api_key:
            raise VannaConfigurationError(
                "OPENAI_API_KEY or GEMINI_API_KEY is required for Vanna."
            )

        try:
            from vanna.base import VannaBase
            from vanna.chromadb.chromadb_vector import ChromaDB_VectorStore
        except ImportError as exc:
            raise VannaConfigurationError(
                "Install the W7D4 requirements to enable Vanna SQL generation."
            ) from exc

        resolved_provider = provider.strip().lower()
        if resolved_provider == "gemini":
            import requests

            clean_model = model.strip()
            if clean_model.startswith("gemini/"):
                clean_model = clean_model.split("/", 1)[1]
            if clean_model.startswith("models/"):
                clean_model = clean_model.split("/", 1)[1]
            if not clean_model:
                clean_model = "gemini-2.5-flash"

            class TradeSightGeminiVanna(ChromaDB_VectorStore, VannaBase):
                def __init__(self, config: dict[str, Any]) -> None:
                    ChromaDB_VectorStore.__init__(self, config=config)
                    VannaBase.__init__(self, config=config)
                    self._api_key = config["api_key"]
                    self._model = config["model"]

                def system_message(self, message: str) -> dict[str, str]:
                    return {"role": "system", "content": message}

                def user_message(self, message: str) -> dict[str, str]:
                    return {"role": "user", "content": message}

                def assistant_message(self, message: str) -> dict[str, str]:
                    return {"role": "assistant", "content": message}

                def submit_prompt(self, prompt: Any, **kwargs: Any) -> str:
                    if isinstance(prompt, list):
                        parts = [
                            f"{m.get('role', 'user').upper()}: {m.get('content', '')}"
                            for m in prompt
                        ]
                        prompt_text = "\n\n".join(parts)
                    else:
                        prompt_text = str(prompt)

                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{self._model}:generateContent"
                    )
                    payload = {
                        "contents": [{"parts": [{"text": prompt_text}]}],
                        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 1000},
                    }
                    response = None
                    for attempt in range(3):
                        response = requests.post(
                            url,
                            params={"key": self._api_key},
                            json=payload,
                            timeout=60,
                        )
                        if response.status_code not in (429, 503) or attempt == 2:
                            break
                        time.sleep(2 * (attempt + 1))

                    assert response is not None
                    if response.status_code != 200:
                        raise SQLQueryExecutionError(
                            f"Gemini API error ({response.status_code}): {response.text}"
                        )
                    data = response.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        raise SQLQueryExecutionError(f"Gemini returned no candidates: {data}")
                    text_parts = candidates[0].get("content", {}).get("parts", [])
                    return _strip_sql_fences("".join(p.get("text", "") for p in text_parts))

            config: dict[str, Any] = {
                "api_key": api_key,
                "model": clean_model,
                "client": "in-memory",
            }
            vanna: Any = TradeSightGeminiVanna(config=config)
        else:
            try:
                from vanna.openai.openai_chat import OpenAI_Chat
            except ImportError as exc:
                raise VannaConfigurationError(
                    "Install vanna[chromadb,openai] to enable OpenAI Vanna generation."
                ) from exc

            class TradeSightOpenAIVanna(ChromaDB_VectorStore, OpenAI_Chat):
                def __init__(self, config: dict[str, str]) -> None:
                    ChromaDB_VectorStore.__init__(self, config=config)
                    OpenAI_Chat.__init__(self, config=config)

            vanna = TradeSightOpenAIVanna(
                config={
                    "api_key": api_key,
                    "model": model,
                    "client": "in-memory",
                }
            )

        vanna.connect_to_sqlite(str(Path(database_path).resolve()))
        vanna.train(ddl=get_schema_ddl(database_path))
        for question, sql in TRAINING_PAIRS:
            vanna.train(question=question, sql=sql)
        self._vanna = vanna

    def generate_sql(self, question: str) -> str:
        return _strip_sql_fences(self._vanna.generate_sql(question=question))
