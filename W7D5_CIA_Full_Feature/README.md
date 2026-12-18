# W7D5: CIA Data Analyst Mode - Full Feature

Data Analyst Intern 3M - Week 7, Day 5

## Overview

This project combines the full Week 7 CIA Data Analyst workflow into one end-to-end web application:

1. **CSV Upload & Temp Session Store (`POST /cia/csv-upload`):** Uploads a CSV from the CIA frontend, parses and validates it with Pandas, stores a temporary CSV copy in `temp_sessions/`, and returns schema + preview rows.
2. **PandasAI + Plotly JSON Backend (`POST /cia/analyze`):** Runs natural-language queries through PandasAI (`SmartDataframe`), extracts or aggregates chartable series, and returns both the `answer` and `plotly_json` (`data` + `layout` with plain JSON arrays).
3. **Chart.js CIA Frontend (`GET /`):** Parses the returned `plotly_json` in the browser and renders interactive bar, line, or doughnut charts using Chart.js alongside the PandasAI answer.

## Setup and Verification

```powershell
python -m venv W7D5_CIA_Full_Feature/.venv
W7D5_CIA_Full_Feature\.venv\Scripts\Activate.ps1
pip install -r W7D5_CIA_Full_Feature/requirements.txt
python -m pytest W7D5_CIA_Full_Feature/tests/test_full_feature.py -v
python W7D5_CIA_Full_Feature/main.py
```

`main.py` reuses `GEMINI_API_KEY` from `W5D1_PandasAI/.env` (or `OPENAI_API_KEY` / `PANDASAI_API_KEY` from `W7D5_CIA_Full_Feature/.env`), uploads `da_b2b_orders.csv`, tests 5 natural-language queries end-to-end, and saves `reports/w7d5_verification_report.md` and `reports/w7d5_5_queries_results.json`.

## Launch the CIA Frontend

```powershell
uvicorn W7D5_CIA_Full_Feature.app:app --reload
```

Open `http://127.0.0.1:8000` in your browser to upload a CSV, run the 5 sample queries (or your own questions), and inspect the Chart.js charts and Plotly JSON responses.
