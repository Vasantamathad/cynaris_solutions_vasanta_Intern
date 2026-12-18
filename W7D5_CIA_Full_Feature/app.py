"""FastAPI backend for W7D5 CIA Data Analyst Mode: CSV Upload + PandasAI + Plotly JSON."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from analyst_engine import (  # noqa: E402
    DEFAULT_CSV_PATH,
    CIADataAnalystService,
    CSVUploadError,
    QueryError,
)


class AnalyzeRequest(BaseModel):
    session_id: str = Field(..., description="Session ID from POST /cia/csv-upload")
    question: str = Field(..., description="Natural language analytical question")


def create_app(
    service: CIADataAnalystService | None = None,
    preload_default_csv: bool = True,
) -> FastAPI:
    app = FastAPI(
        title="CIA Data Analyst Mode - Full Feature",
        description="CSV upload with Pandas temp storage, PandasAI queries, and Plotly JSON for Chart.js.",
        version="1.0.0",
    )
    analyst_service = service or CIADataAnalystService()
    app.state.service = analyst_service

    # Preload da_b2b_orders.csv as an optional ready-to-test session if present
    if preload_default_csv and DEFAULT_CSV_PATH.exists():
        default_session = analyst_service.upload_csv(
            DEFAULT_CSV_PATH.read_bytes(), DEFAULT_CSV_PATH.name
        )
        app.state.default_session_id = default_session.session_id
    else:
        app.state.default_session_id = None

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (PACKAGE_DIR / "static" / "index.html").read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "default_session_id": app.state.default_session_id,
            "active_sessions": len(analyst_service.sessions),
        }

    @app.post("/cia/csv-upload")
    async def csv_upload(file: UploadFile = File(...)) -> dict[str, Any]:
        raw_bytes = await file.read()
        try:
            session = analyst_service.upload_csv(raw_bytes, file.filename or "")
        except CSVUploadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "session_id": session.session_id,
            "filename": session.filename,
            "temp_csv_path": str(session.temp_csv_path.name),
            "row_count": session.row_count,
            "column_count": session.column_count,
            "columns": session.columns,
            "dtypes": session.dtypes,
            "preview_rows": session.preview_rows,
        }

    @app.post("/cia/analyze")
    def analyze(payload: AnalyzeRequest) -> dict[str, Any]:
        try:
            return analyst_service.query(payload.session_id, payload.question)
        except QueryError as exc:
            status_code = 404 if "Unknown session_id" in str(exc) else 400
            raise HTTPException(status_code=status_code, detail=str(exc)) from exc

    return app


app = create_app()
