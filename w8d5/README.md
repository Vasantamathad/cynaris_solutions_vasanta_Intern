# W8D5 - Week 8 Project: AI Data Platform (Full Demo + Documentation)

End-to-end production web platform combining Week 8 deliverables into a single deployable FastAPI service: CSV upload, automated 5-insight EDA, natural language charting with Chart.js, Groq/LLM executive summary and business recommendations, and 7-slide PowerPoint report export.

- Deployment URL: [paste live Render / Railway / Vercel URL after deploy]
- 3-Min Demo Video: [paste Loom / Drive / YouTube link after recording]
- Interactive API Docs: `/docs` (Swagger UI) and `/redoc` (ReDoc)

## Features

1. CSV Upload and Sample Loader (`POST /api/upload-csv`, `POST /api/load-sample`)
   - Validates `.csv` uploads cleanly (no `500` errors on empty or invalid files) and extracts 5 automated insights.
2. Natural Language Query + Chart.js (`POST /api/query`)
   - Answers analytical questions on export profit, FX gain/loss by port, shipment status, and shipping mode, and renders interactive bar/doughnut charts on `/`.
3. Executive Summary + Business Recommendations (`POST /api/summary`)
   - Generates a concise ~200-word executive narrative and 3 actionable recommendations using Groq (`GROQ_API_KEY`), Gemini (`GEMINI_API_KEY`), or a deterministic fallback.
4. PowerPoint Report Export (`GET /api/export-ppt/{session_id}`)
   - Exports a 7-slide `.pptx` presentation (title slide + 5 insight slides + executive summary and recommendations slide).

## Tech Stack

- Backend: FastAPI, Uvicorn, Pydantic
- Data and Export: Pandas, python-pptx
- AI Narrative: Groq Python SDK (plus Gemini HTTP fallback and offline template fallback)
- Frontend: HTML, CSS, Vanilla JS, Chart.js
- Testing: Pytest, FastAPI TestClient, HTTPX

## Setup

```powershell
python -m venv w8d5\.venv
w8d5\.venv\Scripts\Activate.ps1
pip install -r w8d5/requirements.txt

# Run automated platform checks
pytest w8d5/test_platform.py -v

# Run locally for demo
uvicorn app:app --app-dir w8d5 --host 0.0.0.0 --port 8000
```

## Production Deployment (Render / Railway / Vercel)

- Render / Railway: set Root Directory to `w8d5`, Build Command `pip install -r requirements.txt`, Start Command `uvicorn app:app --host 0.0.0.0 --port $PORT` (also in `Procfile`). Optional env var: `GROQ_API_KEY`.
- Vercel: set Root Directory to `w8d5`; `vercel.json` builds and routes all traffic to `app.py`.
- Verify live deployment (zero 500 errors):

```powershell
python w8d5/test_platform.py https://your-deployed-url
```

## 3-Min Demo Script

1. 0:00 - 0:40: Open the live URL `/` and `/docs` to show the deployed platform and Swagger API schema.
2. 0:40 - 1:30: Click Load Sample Dataset (or upload `da_b2b_orders.csv`), highlight the 5 auto-EDA cards, and run a query to render Chart.js.
3. 1:30 - 2:20: Generate the AI executive summary and 3 business recommendations, then click Download PPTX and open the 7-slide deck.
4. 2:20 - 3:00: Walk through tech stack, deployment config, and known limitations in README.

## Known Limitations

- In-memory sessions: uploaded datasets and summaries are stored in process memory (`sessions`), so a server restart clears active sessions.
- Single-worker design: multi-worker scaling requires an external session store such as Redis.
- Rule-assisted NL query routing: free-form analytical questions outside supported metrics fall back to numeric column averages.
- Serverless size/memory limits: large CSV uploads can exceed free-tier RAM on Render/Railway or serverless bundle/payload limits on Vercel.
