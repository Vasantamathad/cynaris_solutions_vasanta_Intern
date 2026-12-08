from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from vanna_trainer import (
    TradeSightCustomVanna,
    create_custom_trained_vanna,
    detect_sql_patterns,
    validate_read_only_sql,
)

app = FastAPI(
    title="TradeSight CIA SQL Analyst API (W6D2 Custom Domain Patterns)",
    description="Natural-language-to-SQL service trained on CTEs, Window Functions, CASE buckets, and Star Schema joins.",
    version="2.0.0",
)

_vanna_lock = threading.Lock()
_vanna_instance: TradeSightCustomVanna | None = None


def get_vanna() -> TradeSightCustomVanna:
    """Lazily initialize and cache the custom-trained Vanna instance."""
    global _vanna_instance
    if _vanna_instance is None:
        with _vanna_lock:
            if _vanna_instance is None:
                _vanna_instance = create_custom_trained_vanna()
    return _vanna_instance


class SQLAnalystRequest(BaseModel):
    """Request payload for natural-language SQL queries."""

    question: str = Field(..., min_length=3, max_length=500, description="Domain question in plain English.")
    execute: bool = Field(default=True, description="Whether to execute the generated SQL against SQLite.")
    max_rows: int = Field(default=50, ge=1, le=500, description="Maximum rows returned in JSON response.")


class SQLAnalystResponse(BaseModel):
    """Structured NL-to-SQL answer payload including SQL pattern tags."""

    question: str
    generated_sql: str
    sql_patterns_used: list[str]
    matched_training_examples: list[str]
    generation_mode: str
    row_count: int
    columns: list[str]
    rows: list[dict[str, Any]]
    summary: str
    execution_time_ms: float


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    """Redirect root URL to interactive Swagger docs."""
    return RedirectResponse(url="/docs")


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Return service readiness and custom Vanna training counts."""
    vn = get_vanna()
    training_df = vn.get_training_data()
    qa_count = int((training_df["training_data_type"] == "sql").sum()) if not training_df.empty else 0
    return {
        "status": "ok",
        "service": "cia-sql-analyst-w6d2",
        "database": "tradesight.db",
        "custom_patterns_enabled": True,
        "trained_qa_pairs": qa_count,
        "total_training_items": int(len(training_df)),
    }


@app.post("/cia/sql-analyst", response_model=SQLAnalystResponse)
def cia_sql_analyst(payload: SQLAnalystRequest) -> SQLAnalystResponse:
    """Translate a domain business question into custom SQL and optionally execute it."""
    t0 = time.perf_counter()
    vn = get_vanna()

    raw_sql = vn.generate_sql(question=payload.question, allow_llm_to_see_data=False)
    if not raw_sql:
        raise HTTPException(status_code=422, detail="Could not generate SQL for the provided question.")

    try:
        safe_sql = validate_read_only_sql(raw_sql)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Unsafe or invalid SQL generated: {exc}") from exc

    patterns_used = detect_sql_patterns(safe_sql)
    matched_examples = list(vn.last_matched_examples)

    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    row_count = 0

    if payload.execute:
        try:
            df = vn.run_sql(safe_sql)
            if df is not None:
                row_count = int(len(df))
                columns = [str(c) for c in df.columns]
                rows = df.head(payload.max_rows).to_dict(orient="records")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"SQL execution failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary = (
        f"Generated read-only SQL ({', '.join(patterns_used)}) returning {row_count} row(s) in {elapsed_ms} ms."
        if payload.execute
        else f"Generated read-only SQL ({', '.join(patterns_used)}) without execution in {elapsed_ms} ms."
    )

    return SQLAnalystResponse(
        question=payload.question,
        generated_sql=safe_sql,
        sql_patterns_used=patterns_used,
        matched_training_examples=matched_examples,
        generation_mode=vn.last_generation_mode,
        row_count=row_count,
        columns=columns,
        rows=rows,
        summary=summary,
        execution_time_ms=elapsed_ms,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
