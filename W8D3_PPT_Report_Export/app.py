"""FastAPI backend for W8D3 PPT Report Export using python-pptx."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from ppt_exporter import (  # noqa: E402
    DEFAULT_CSV_PATH,
    CSVInputError,
    GroqSummaryError,
    PPTReportService,
    SessionNotFoundError,
)


class SummaryRequest(BaseModel):
    session_id: str = Field(..., description="Session ID returned by POST /cia/csv-upload")


def create_app(
    service: PPTReportService | None = None,
    preload_default_csv: bool = True,
) -> FastAPI:
    app = FastAPI(
        title="CIA PPT Report Export - python-pptx + Groq",
        description="W8D3 flow: upload CSV -> 5 visual EDA insights -> Groq summary -> 7-slide PPTX export.",
        version="1.0.0",
    )
    svc = service or PPTReportService()
    app.state.service = svc

    if preload_default_csv and DEFAULT_CSV_PATH.exists():
        default_sess = svc.upload_csv(DEFAULT_CSV_PATH.read_bytes(), DEFAULT_CSV_PATH.name)
        app.state.default_session_id = default_sess.session_id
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
            "active_sessions": len(svc.sessions),
        }

    @app.post("/cia/csv-upload")
    async def upload_csv(file: UploadFile = File(...)) -> dict[str, Any]:
        raw_bytes = await file.read()
        try:
            session = svc.upload_csv(raw_bytes, file.filename or "")
        except CSVInputError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "session_id": session.session_id,
            "filename": session.filename,
            "row_count": session.row_count,
            "column_count": session.column_count,
            "columns": session.columns,
            "insights": [item.to_dict() for item in session.insights],
        }

    @app.get("/cia/session/{session_id}")
    def get_session(session_id: str) -> dict[str, Any]:
        try:
            session = svc.get_session(session_id)
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "session_id": session.session_id,
            "filename": session.filename,
            "row_count": session.row_count,
            "column_count": session.column_count,
            "insights": [item.to_dict() for item in session.insights],
            "executive_summary": session.executive_summary,
            "word_count": session.word_count,
            "recommendations": session.recommendations,
        }

    @app.post("/cia/exec-summary")
    def exec_summary(payload: SummaryRequest) -> dict[str, Any]:
        try:
            return svc.generate_summary(payload.session_id)
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except GroqSummaryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/cia/export-ppt/{session_id}")
    def export_ppt(session_id: str) -> Response:
        try:
            ppt_bytes, filename = svc.export_ppt(session_id)
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        return Response(
            content=ppt_bytes,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return app


app = create_app()
