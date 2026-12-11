"""
FastAPI CIA & Interactive NL SQL CRM Dashboard API (W6D5).

Endpoints:
- GET  /                  -> Redirects to interactive CRM Dashboard UI (/dashboard)
- GET  /dashboard         -> Interactive HTML/JS NL SQL Dashboard for CRM Data
- GET  /health            -> Readiness & training status
- GET  /cia/crm-overview  -> Live headline CRM KPIs & stage funnel snapshot
- POST /cia/sql-analyst   -> NL-to-SQL CRM query execution endpoint
"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from vanna_crm import (
    IndianCRMVanna,
    create_crm_trained_vanna,
    recommend_crm_chart,
    validate_read_only_sql,
)

app = FastAPI(
    title="TradeSight Indian CRM — NL SQL Dashboard & CIA API (W6D5)",
    description="Interactive NL-to-SQL CRM analytics powered by Vanna and SQLite.",
    version="1.0.0",
)

_vanna_lock = threading.Lock()
_vanna_instance: IndianCRMVanna | None = None


def get_vanna() -> IndianCRMVanna:
    """Lazily initialize and cache the trained CRM Vanna instance."""
    global _vanna_instance
    if _vanna_instance is None:
        with _vanna_lock:
            if _vanna_instance is None:
                _vanna_instance = create_crm_trained_vanna()
    return _vanna_instance


class SQLAnalystRequest(BaseModel):
    """Request payload for natural-language CRM SQL queries."""

    question: str = Field(..., min_length=3, max_length=500, description="CRM question in plain English.")
    execute: bool = Field(default=True, description="Whether to execute the generated SQL against SQLite.")
    max_rows: int = Field(default=50, ge=1, le=500, description="Maximum rows returned in JSON response.")


class SQLAnalystResponse(BaseModel):
    """Structured CRM NL-to-SQL response payload."""

    question: str
    generated_sql: str
    generation_mode: str
    recommended_chart: str
    crm_takeaway: str
    matched_training_examples: list[str]
    row_count: int
    columns: list[str]
    rows: list[dict[str, Any]]
    summary: str
    execution_time_ms: float


_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>W6D5: Indian CRM NL-to-SQL Dashboard</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
    .wrap { max-width: 1120px; margin: 0 auto; }
    h1 { margin: 0 0 6px; font-size: 24px; color: #38bdf8; }
    .sub { color: #94a3b8; margin-bottom: 20px; font-size: 14px; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 14px; margin-bottom: 22px; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 14px 16px; }
    .card .lbl { font-size: 11px; color: #94a3b8; text-transform: uppercase; letter-spacing: .05em; }
    .card .val { font-size: 24px; font-weight: 700; margin-top: 6px; color: #f8fafc; }
    .query-box { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 16px; margin-bottom: 18px; }
    .row { display: flex; gap: 10px; }
    input[type=text] { flex: 1; padding: 10px 12px; border-radius: 8px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-size: 14px; }
    button { background: #0284c7; color: #fff; border: none; border-radius: 8px; padding: 10px 18px; font-weight: 600; cursor: pointer; }
    button:hover { background: #0369a1; }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .chip { background: #334155; color: #e2e8f0; border: none; border-radius: 999px; padding: 5px 12px; font-size: 12px; cursor: pointer; }
    .chip:hover { background: #475569; }
    pre { background: #020617; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 12.5px; color: #7dd3fc; border: 1px solid #1e293b; }
    table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }
    th, td { padding: 8px 10px; border-bottom: 1px solid #334155; text-align: left; }
    th { background: #0f172a; color: #38bdf8; }
    .badge { display: inline-block; background: #14532d; color: #86efac; padding: 2px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Indian B2B CRM — Natural Language SQL Dashboard (W6D5)</h1>
    <div class="sub">Powered by Vanna NL-to-SQL + FastAPI (<code>POST /cia/sql-analyst</code>) | <a href="/docs" style="color:#38bdf8">Swagger API Docs</a></div>
    <div class="kpis" id="kpis"></div>
    <div class="query-box">
      <div class="row">
        <input id="qInput" type="text" value="Compare industry won revenue in Cr and win rate % ordered descending." />
        <button onclick="askCrm()">Run NL Query</button>
      </div>
      <div class="chips">
        <button class="chip" onclick="pick(this.textContent)">Compare industry won revenue in Cr and win rate % ordered descending.</button>
        <button class="chip" onclick="pick(this.textContent)">Show closed lost deal count and lost revenue in Cr by loss reason.</button>
        <button class="chip" onclick="pick(this.textContent)">Show open pipeline and weighted pipeline in Cr by region.</button>
        <button class="chip" onclick="pick(this.textContent)">List the top 5 largest open deals currently in Negotiation stage.</button>
        <button class="chip" onclick="pick(this.textContent)">Compare lead sources by total deals, closed-won revenue in Cr, and win rate percentage.</button>
      </div>
    </div>
    <div class="card" id="resultCard" style="display:none">
      <div><span class="badge" id="chartBadge"></span> <span id="takeaway" style="margin-left:8px;font-weight:600"></span></div>
      <pre id="sqlOut"></pre>
      <div id="tableWrap"></div>
    </div>
  </div>
  <script>
    async function loadOverview() {
      const res = await fetch('/cia/crm-overview');
      const data = await res.json();
      const k = data.kpis;
      const cards = [
        ['Total CRM Deals', k.total_deals],
        ['Open Pipeline (INR Cr)', 'INR ' + k.open_pipeline_inr_cr + ' Cr'],
        ['Closed-Won Revenue', 'INR ' + k.closed_won_inr_cr + ' Cr'],
        ['Win Rate %', k.win_rate_pct + '%'],
        ['Avg Sales Cycle', k.avg_sales_cycle_days + ' days']
      ];
      document.getElementById('kpis').innerHTML = cards.map(
        c => `<div class="card"><div class="lbl">${c[0]}</div><div class="val">${c[1]}</div></div>`
      ).join('');
    }
    function pick(txt) {
      document.getElementById('qInput').value = txt;
      askCrm();
    }
    async function askCrm() {
      const q = document.getElementById('qInput').value;
      const res = await fetch('/cia/sql-analyst', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({question: q, execute: true, max_rows: 25})
      });
      const d = await res.json();
      document.getElementById('resultCard').style.display = 'block';
      document.getElementById('chartBadge').textContent = 'Chart: ' + d.recommended_chart;
      document.getElementById('takeaway').textContent = d.crm_takeaway;
      document.getElementById('sqlOut').textContent = d.generated_sql;
      if (!d.rows.length) { document.getElementById('tableWrap').innerHTML = '<p>No rows.</p>'; return; }
      const ths = d.columns.map(c => `<th>${c}</th>`).join('');
      const trs = d.rows.map(r => '<tr>' + d.columns.map(c => `<td>${r[c]}</td>`).join('') + '</tr>').join('');
      document.getElementById('tableWrap').innerHTML = `<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`;
    }
    loadOverview().then(askCrm);
  </script>
</body>
</html>"""


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    """Redirect root URL to the interactive CRM NL SQL Dashboard."""
    return RedirectResponse(url="/dashboard")


@app.get("/dashboard", response_class=HTMLResponse)
def crm_dashboard() -> HTMLResponse:
    """Serve the interactive NL-to-SQL CRM Dashboard UI."""
    return HTMLResponse(content=_DASHBOARD_HTML)


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Return service readiness and CRM Vanna training metrics."""
    vn = get_vanna()
    training_df = vn.get_training_data()
    qa_count = int((training_df["training_data_type"] == "sql").sum()) if not training_df.empty else 0
    return {
        "status": "ok",
        "service": "cia-crm-nl-sql-dashboard",
        "database": "indian_crm.db",
        "trained_qa_pairs": qa_count,
        "total_training_items": int(len(training_df)),
    }


@app.get("/cia/crm-overview")
def crm_overview() -> dict[str, Any]:
    """Return headline CRM KPIs and funnel snapshot for dashboard initialization."""
    vn = get_vanna()
    kpi_df = vn.run_sql("SELECT * FROM vw_crm_pipeline_kpis;")
    stage_df = vn.run_sql(
        "SELECT stage, COUNT(*) AS deals, "
        "ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS deal_value_inr_cr "
        "FROM crm_deals GROUP BY stage ORDER BY deal_value_inr_cr DESC;"
    )
    return {
        "kpis": kpi_df.iloc[0].to_dict(),
        "stages": stage_df.to_dict(orient="records"),
    }


@app.post("/cia/sql-analyst", response_model=SQLAnalystResponse)
def cia_sql_analyst(payload: SQLAnalystRequest) -> SQLAnalystResponse:
    """Translate a natural-language CRM question into read-only SQL and execute it."""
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
    chart = "table"
    takeaway = "SQL generated without execution."

    if payload.execute:
        try:
            df = vn.run_sql(safe_sql)
            if df is not None:
                row_count = int(len(df))
                columns = [str(c) for c in df.columns]
                rows = df.head(payload.max_rows).to_dict(orient="records")
                chart, takeaway = recommend_crm_chart(payload.question, df)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"SQL execution failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary = (
        f"Generated read-only SQL ({vn.last_generation_mode}) -> `{chart}` ({row_count} row(s), {elapsed_ms} ms)."
        if payload.execute
        else f"Generated read-only SQL without execution in {elapsed_ms} ms."
    )

    return SQLAnalystResponse(
        question=payload.question,
        generated_sql=safe_sql,
        generation_mode=vn.last_generation_mode,
        recommended_chart=chart,
        crm_takeaway=takeaway,
        matched_training_examples=matched_examples,
        row_count=row_count,
        columns=columns,
        rows=rows,
        summary=summary,
        execution_time_ms=elapsed_ms,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
