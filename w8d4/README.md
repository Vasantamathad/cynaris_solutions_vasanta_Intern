W8D4 - CIA Data Analyst Production Deployment & API Docs

Production-ready FastAPI application for CSV upload, automated EDA insights, natural language charting, AI executive summaries, and 7-slide PowerPoint export.

-Deployment URL:`[Deployment URL: paste live Render/Railway/Vercel link after deploy]`
-Demo Video (3 min):`[Demo Video (3 min): paste Loom/Drive link after recording]`
-Interactive API Docs:`/docs` (Swagger UI) and `/redoc` (ReDoc)

Features

1.CSV Upload & Bundled Sample Loader
   - Upload any CSV via `POST /api/upload-csv` or load the bundled B2B export sample via `POST /api/load-sample`.
   - Extracts dataset shape and 5 key operational insights using Pandas.
2.Natural Language Query + Chart.js Frontend
   - Ask business questions (`POST /api/query`) and render interactive bar/line charts in the browser (`/`).
3.AI Executive Summary (~200 words)
   - Generates an executive summary and actionable recommendations via `POST /api/summary` using Groq (`GROQ_API_KEY`) or Gemini (`GEMINI_API_KEY`), with a deterministic fallback if no API key is configured.
4.PowerPoint Report Export (7 slides)
   - Downloads a formatted `.pptx` deck (`GET /api/export-ppt/{session_id}`) with a title slide, 5 insight slides, and a recommendations slide.
5.Production Safety
   - Input validation returns structured `400`/`404`/`422` JSON responses and catches unexpected errors globally so users do not hit unhandled HTTP `500` failures.

Tech Stack

-Backend:FastAPI, Uvicorn, Pydantic
-Data & Export:Pandas, `python-pptx`
-LLM Integration:Groq SDK (optional Gemini REST fallback + deterministic fallback)
-Frontend:Vanilla HTML/CSS/JS + Chart.js
-Testing:Pytest, FastAPI `TestClient`, HTTPX

Local Setup & Smoke Tests

powershell
python -m venv w8d4\.venv
w8d4\.venv\Scripts\Activate.ps1
pip install -r w8d4/requirements.txt

Run offline smoke tests
pytest w8d4/test_deploy.py -v

Start local server
uvicorn app:app --app-dir w8d4 --host 0.0.0.0 --port 8000

Open `http://localhost:8000` for the web UI, `http://localhost:8000/docs` for Swagger UI, and `http://localhost:8000/health` for the health check.

API Documentation

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Web UI with CSV upload, Chart.js viewer, summary generator, and PPT download |
| `GET` | `/health` | Service health status, version, and active session count |
| `GET` | `/docs` | Interactive OpenAPI / Swagger UI documentation |
| `GET` | `/redoc` | ReDoc API documentation |
| `POST` | `/api/load-sample` | Load bundled B2B export dataset into a session |
| `POST` | `/api/upload-csv` | Upload a `.csv` file (multipart form field `file`) and extract 5 insights |
| `POST` | `/api/query` | Run natural language query (`session_id`, `question`) and return chart data |
| `POST` | `/api/summary` | Generate ~200-word executive summary and recommendations (`session_id`) |
| `GET` | `/api/export-ppt/{session_id}` | Download 7-slide `.pptx` report for the session |

Production Deployment

The `w8d4` folder is self-contained and includes `Procfile`, `vercel.json`, and `requirements.txt`.

Option A: Render / Railway (Recommended)
1.Connect this GitHub repository and set Root Directory to `w8d4`.
2.Build Command:`pip install -r requirements.txt`
3.Start Command:`uvicorn app:app --host 0.0.0.0 --port $PORT` (also defined in `Procfile`).
4.Optional environment variable: `GROQ_API_KEY` (app falls back cleanly if omitted).

Option B: Vercel
1.Set Root Directory to `w8d4`.
2.`vercel.json` routes all requests to `app.py`.

Verify Live Deployment

powershell
python w8d4/test_deploy.py https://your-deployed-url

Known Limitations

-In-memory session store:Uploaded datasets and generated summaries are kept in process memory (`SESSIONS` dict), so restarting the server or scaling beyond 1 worker clears active sessions.
-Single-worker design: Multi-worker deployments without an external store (Redis/Postgres) will not share `session_id` state across workers.
-Heuristic NL querying & fallback narrative:Query routing uses keyword matching over common business metrics, and without `GROQ_API_KEY` or `GEMINI_API_KEY` the narrative uses a deterministic template instead of an LLM.
-Upload size:Very large CSV files may hit free-tier memory limits on Render/Railway or serverless payload limits on Vercel.
