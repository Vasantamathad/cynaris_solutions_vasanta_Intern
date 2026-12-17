"""FastAPI endpoint for natural-language SQL analysis in CIA."""

from __future__ import annotations

import os
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from sql_analyst import (
    SQLGenerator,
    SQLQueryExecutionError,
    UnsafeQueryError,
    VannaConfigurationError,
    VannaSQLGenerator,
    analyze_question,
)

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_DATABASE_PATH = (
    PACKAGE_DIR.parent / "W6D1_Vanna_NL_to_SQL" / "data" / "tradesight.db"
)


class SQLAnalystRequest(BaseModel):
    """Natural-language request for the CIA SQL analyst."""

    question: str = Field(min_length=3, max_length=500)


def create_app(
    database_path: str | Path | None = None,
    generator: SQLGenerator | None = None,
) -> FastAPI:
    """Create the CIA SQL endpoint, allowing a test generator to be injected."""
    resolved_database_path = Path(
        database_path or os.getenv("CIA_SQLITE_PATH") or DEFAULT_DATABASE_PATH
    ).resolve()
    app = FastAPI(
        title="CIA SQL Analyst - Vanna",
        description="W7D4 read-only natural-language SQL analysis for TradeSight.",
        version="1.0.0",
    )
    app.state.database_path = resolved_database_path
    app.state.generator = generator
    generator_lock = Lock()

    def get_generator() -> SQLGenerator:
        active_generator: SQLGenerator | None = app.state.generator
        if active_generator is not None:
            return active_generator

        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        if openai_key and openai_key != "your_api_key_here":
            provider = "openai"
            api_key = openai_key
            model = os.getenv("VANNA_MODEL", "gpt-4o-mini")
        elif gemini_key:
            provider = "gemini"
            api_key = gemini_key
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        else:
            raise HTTPException(
                status_code=503,
                detail="Set OPENAI_API_KEY or GEMINI_API_KEY to enable Vanna SQL generation.",
            )

        with generator_lock:
            active_generator = app.state.generator
            if active_generator is None:
                try:
                    active_generator = VannaSQLGenerator(
                        database_path=resolved_database_path,
                        api_key=api_key,
                        model=model,
                        provider=provider,
                    )
                except VannaConfigurationError as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
                app.state.generator = active_generator
        return active_generator

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "database_available": resolved_database_path.is_file(),
            "vanna_configured": app.state.generator is not None
            or bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")),
        }

    @app.post("/cia/sql-analyst")
    def sql_analyst(payload: SQLAnalystRequest) -> dict[str, object]:
        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=422, detail="Question cannot be blank.")
        if not resolved_database_path.is_file():
            raise HTTPException(
                status_code=503,
                detail=f"SQLite database not found: {resolved_database_path}",
            )

        active_generator = get_generator()
        try:
            result = analyze_question(
                question=question,
                database_path=resolved_database_path,
                generator=active_generator,
            )
        except UnsafeQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except SQLQueryExecutionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return {"question": question, **result}

    return app


app = create_app()
