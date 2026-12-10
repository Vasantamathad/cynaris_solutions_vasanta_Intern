"""
FastAPI CIA endpoint combining Vanna NL-to-SQL with Superset Executive Reporting.

Endpoints:
- GET  /                        -> Redirects to Swagger UI (/docs)
- GET  /health                  -> Service readiness & training counts
- POST /cia/sql-analyst         -> NL-to-SQL + Superset chart recommendation + executive insight
- POST /cia/executive-briefing  -> Multi-panel executive dashboard query bundle
"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from vanna_exec import (
    TradeSightExecVanna,
    create_exec_trained_vanna,
    recommend_superset_chart,
    validate_read_only_sql,
)

app = FastAPI(
    title="TradeSight CIA Vanna + Superset Executive API (W6D4)",
    description="Combines Vanna NL-to-SQL with Apache Superset chart recommendations and boardroom reporting.",
    version="1.0.0",
)

_vanna_lock = threading.Lock()
_vanna_instance: TradeSightExecVanna | None = None


def get_vanna() -> TradeSightExecVanna:
    """Lazily initialize and cache the executive-trained Vanna instance."""
    global _vanna_instance
    if _vanna_instance is None:
        with _vanna_lock:
            if _vanna_instance is None:
                _vanna_instance = create_exec_trained_vanna()
    return _vanna_instance


class SQLAnalystRequest(BaseModel):
    """Request payload for natural-language executive SQL queries."""

    question: str = Field(..., min_length=3, max_length=500, description="Executive question in plain English.")
    execute: bool = Field(default=True, description="Whether to execute the generated SQL against SQLite.")
    max_rows: int = Field(default=50, ge=1, le=500, description="Maximum rows returned in JSON response.")


class SQLAnalystResponse(BaseModel):
    """Structured NL-to-SQL + Superset chart recommendation payload."""

    question: str
    generated_sql: str
    generation_mode: str
    superset_chart_type: str
    executive_takeaway: str
    matched_training_examples: list[str]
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
    """Return service readiness and Vanna executive training metrics."""
    vn = get_vanna()
    training_df = vn.get_training_data()
    qa_count = int((training_df["training_data_type"] == "sql").sum()) if not training_df.empty else 0
    return {
        "status": "ok",
        "service": "cia-vanna-superset-exec",
        "database": "tradesight_exec.db",
        "trained_qa_pairs": qa_count,
        "total_training_items": int(len(training_df)),
    }


@app.post("/cia/sql-analyst", response_model=SQLAnalystResponse)
def cia_sql_analyst(payload: SQLAnalystRequest) -> SQLAnalystResponse:
    """Translate an executive question into SQL, execute safely, and recommend Superset chart."""
    t0 = time.perf_counter()
    vn = get_vanna()

    raw_sql = vn.generate_sql(question=payload.question, allow_llm_to_see_data=False)
    if not raw_sql:
        raise HTTPException(status_code=422, detail="Could not generate SQL for the provided question.")

    try:
        safe_sql = validate_read_only_sql(raw_sql)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Unsafe or invalid SQL generated: {exc}") from exc

    matched_examples = list(vn.last_matched_examples)
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    row_count = 0
    chart_type = "table"
    takeaway = "SQL generated without execution."

    if payload.execute:
        try:
            df = vn.run_sql(safe_sql)
            if df is not None:
                row_count = int(len(df))
                columns = [str(c) for c in df.columns]
                rows = df.head(payload.max_rows).to_dict(orient="records")
                chart_type, takeaway = recommend_superset_chart(payload.question, df)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"SQL execution failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary = (
        f"Generated read-only SQL ({vn.last_generation_mode}) -> Superset `{chart_type}` ({row_count} row(s), {elapsed_ms} ms)."
        if payload.execute
        else f"Generated read-only SQL without execution in {elapsed_ms} ms."
    )

    return SQLAnalystResponse(
        question=payload.question,
        generated_sql=safe_sql,
        generation_mode=vn.last_generation_mode,
        superset_chart_type=chart_type,
        executive_takeaway=takeaway,
        matched_training_examples=matched_examples,
        row_count=row_count,
        columns=columns,
        rows=rows,
        summary=summary,
        execution_time_ms=elapsed_ms,
    )


@app.post("/cia/executive-briefing")
def executive_briefing() -> dict[str, Any]:
    """Run a 4-panel executive briefing bundle ready for Superset dashboards."""
    briefing_questions = [
        "Show the headline C-suite KPI summary of total orders, realized revenue in Cr, gross profit in Cr, margin %, and net FX impact in Lakhs.",
        "Show realized revenue, gross profit in Cr, and avg margin % by client tier.",
        "Summarize quarterly realized revenue and gross profit trends in Cr ordered chronologically.",
        "Compare origin port and shipping mode on revenue in Cr, transit days, and compliance exception %.",
    ]
    panels = [
        cia_sql_analyst(SQLAnalystRequest(question=q, execute=True, max_rows=20)).model_dump()
        for q in briefing_questions
    ]
    return {"panel_count": len(panels), "panels": panels}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)

