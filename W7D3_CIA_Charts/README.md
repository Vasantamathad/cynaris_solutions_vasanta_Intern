# W7D3: CIA Chart Generation - Plotly + ECharts in CIA Frontend

Data Analyst Intern 3M - Week 7, Day 3

## Core Concept and Relevance

When an analyst or business user asks a question in CIA (Conversational Intelligence Analyst) mode, returning raw tables alone is hard to scan during operational reviews. Generating interactive chart specifications directly from backend queries lets the frontend render rich, responsive charts on demand.

- **Plotly** works natively in Python (`plotly.express` / `plotly.graph_objects`), supports zoom/hover/export out of the box, and serializes cleanly via `fig.to_json()` for frontend `Plotly.newPlot()`.
- **Apache ECharts** uses lightweight JSON `option` objects (`xAxis`, `yAxis`, `series`, `tooltip`), renders smoothly on large datasets, and is widely adopted in Indian SaaS, fintech, and enterprise BI portals (including TCS/Infosys client dashboards).

## Folder Structure

- `chart_engine.py` - loads CSV data, maps natural-language prompts to chart intents, and returns both Plotly specs (`plotly_spec`) and Apache ECharts configs (`echarts_option`).
- `app.py` - FastAPI service exposing `GET /` (CIA Frontend), `GET /health`, `POST /cia/upload-csv`, and `POST /cia/generate-chart`.
- `static/index.html` - CIA Frontend loading Plotly.js and ECharts to render side-by-side interactive charts from CSV uploads and prompts.
- `main.py` - CLI runner exporting all 5 Plotly HTML charts and ECharts JSON options into `reports/`.
- `tests/test_charts.py` - unit and FastAPI endpoint tests.

## Setup and Verification

```powershell
python -m venv W7D3_CIA_Charts/.venv
W7D3_CIA_Charts\.venv\Scripts\Activate.ps1
pip install -r W7D3_CIA_Charts/requirements.txt
python -m pytest W7D3_CIA_Charts/tests/test_charts.py -v
python W7D3_CIA_Charts/main.py
```

## Launch the CIA Frontend

```powershell
uvicorn W7D3_CIA_Charts.app:app --reload
```

Open `http://127.0.0.1:8000` in your browser to upload a CSV, enter natural-language prompts (or click quick presets), and toggle between Plotly, ECharts, or Side-by-Side view.
