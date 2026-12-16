"""FastAPI server for W7D3 CIA Chart Generation (Plotly + ECharts in CIA Frontend)."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from chart_engine import (  # noqa: E402
    CHART_BUILDERS,
    DEFAULT_CSV_PATH,
    ChartInputError,
    generate_chart_bundle,
    load_csv_bytes,
    load_csv_file,
)


class ChartGenerateRequest(BaseModel):
    """Request body for generating Plotly + ECharts specifications."""

    session_id: str = Field(default="default", description="CSV session ID or 'default'")
    prompt: str | None = Field(default=None, description="Natural language chart query")
    chart_type: str | None = Field(default=None, description="Optional explicit chart key")


def create_app(default_csv: Path | None = None) -> FastAPI:
    """Create FastAPI app with preloaded Indian export dataset and CIA frontend."""
    app = FastAPI(
        title="CIA Chart Generation - Plotly + ECharts",
        description="W7D3 backend serving Plotly and Apache ECharts chart specs to the CIA frontend.",
        version="1.0.0",
    )

    csv_path = default_csv or DEFAULT_CSV_PATH
    sessions: dict[str, dict[str, Any]] = {}
    if csv_path.exists():
        default_df = load_csv_file(csv_path)
        sessions["default"] = {"filename": csv_path.name, "df": default_df}
    app.state.sessions = sessions

    @app.get("/", response_class=HTMLResponse)
    def serve_frontend() -> str:
        html_path = PACKAGE_DIR / "static" / "index.html"
        return html_path.read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "sessions": list(app.state.sessions.keys()),
            "supported_charts": list(CHART_BUILDERS.keys()),
        }

    @app.post("/cia/upload-csv")
    async def upload_csv(file: UploadFile = File(...)) -> dict[str, Any]:
        raw_bytes = await file.read()
        try:
            df: pd.DataFrame = load_csv_bytes(raw_bytes, file.filename or "")
        except ChartInputError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        session_id = str(uuid.uuid4())[:8]
        app.state.sessions[session_id] = {"filename": file.filename, "df": df}
        return {
            "session_id": session_id,
            "filename": file.filename,
            "rows": len(df),
            "columns": list(df.columns),
        }

    @app.post("/cia/generate-chart")
    def generate_chart(payload: ChartGenerateRequest) -> dict[str, Any]:
        session = app.state.sessions.get(payload.session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Unknown session_id '{payload.session_id}'.")

        try:
            bundle = generate_chart_bundle(
                session["df"],
                prompt=payload.prompt,
                chart_type=payload.chart_type,
            )
        except ChartInputError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Missing required column in dataset for this chart: {exc}",
            ) from exc

        return {
            "session_id": payload.session_id,
            "dataset": session["filename"],
            **bundle,
        }

    return app


app = create_app()
