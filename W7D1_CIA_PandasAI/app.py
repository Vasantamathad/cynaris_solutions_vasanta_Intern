"""FastAPI service for CIA Data Analyst Mode: CSV Upload + PandasAI Queries."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from analyst_engine import (  # noqa: E402
    CIAPandasAIAnalyst,
    CSVValidationError,
    EmptyQueryError,
    PandasAIQueryError,
    SessionNotFoundError,
)


class PandasAIQueryRequest(BaseModel):
    """Request payload for querying an uploaded CSV dataset in natural language."""

    session_id: str = Field(..., description="Session ID returned by POST /cia/csv-upload")
    question: str = Field(..., description="Natural language analytical question")


def create_app(analyst: CIAPandasAIAnalyst | None = None) -> FastAPI:
    """Factory creating the FastAPI app so tests can inject a custom analyst/runner."""
    app = FastAPI(
        title="CIA Data Analyst Mode — CSV Upload + PandasAI",
        description="W7D1 service enabling CSV uploads, natural-language analytics, and error logging.",
        version="1.0.0",
    )
    app.state.analyst = analyst or CIAPandasAIAnalyst()

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "active_sessions": len(app.state.analyst.sessions),
        }

    @app.post("/cia/csv-upload")
    async def upload_csv(file: UploadFile = File(...)) -> dict[str, Any]:
        raw_bytes = await file.read()
        try:
            session = app.state.analyst.register_csv_bytes(raw_bytes, file.filename or "")
        except CSVValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "session_id": session.session_id,
            "filename": session.filename,
            "row_count": session.row_count,
            "column_count": session.column_count,
            "columns": session.columns,
            "dtypes": session.dtypes,
            "sample_rows": session.sample_rows,
        }

    @app.post("/cia/pandasai-query")
    def query_csv(payload: PandasAIQueryRequest) -> dict[str, Any]:
        try:
            return app.state.analyst.ask(payload.session_id, payload.question)
        except EmptyQueryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PandasAIQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/cia/errors")
    def get_error_logs() -> dict[str, Any]:
        records = app.state.analyst.error_logger.read_error_records()
        return {"count": len(records), "errors": records}

    return app


app = create_app()
