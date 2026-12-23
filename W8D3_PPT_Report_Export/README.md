# W8D3: PPT Report Export using python-pptx

Data Analyst Intern 3M - Week 8, Day 3

## Overview

This module builds a visual PowerPoint report exporter (`python-pptx`) integrated with automated Pandas EDA, `matplotlib` chart rendering, and Groq executive summary generation:

1. **CSV Upload & 5 Visual Insights (`POST /cia/csv-upload`):** Parses the uploaded CSV with Pandas, saves a temp file in `temp_sessions/`, and extracts 5 insights paired with chart series.
2. **Groq Executive Summary (`POST /cia/exec-summary`):** Sends the 5 insights to Groq (`llama-3.3-70b-versatile`, with Gemini fallback if `GROQ_API_KEY` is blank) to generate a ~200-word narrative and 3 action items.
3. **Visual 7-Slide PPTX Export (`GET /cia/export-ppt/{session_id}`):** Builds a widescreen `.pptx` deck containing:
   - Slide 1: Cover / Title Slide
   - Slides 2-6: 5 Insight Slides, each pairing KPI callouts + bullets with an embedded `matplotlib` PNG chart
   - Slide 7: AI Executive Summary + Strategic Recommendations
   - Slide numbers and presenter speaker notes on all 7 slides

## Setup & Verification

```powershell
python -m venv W8D3_PPT_Report_Export/.venv
W8D3_PPT_Report_Export\.venv\Scripts\Activate.ps1
pip install -r W8D3_PPT_Report_Export/requirements.txt
Copy-Item W8D3_PPT_Report_Export/.env.example W8D3_PPT_Report_Export/.env
python -m pytest W8D3_PPT_Report_Export/tests/test_ppt_export.py -v
python W8D3_PPT_Report_Export/main.py
```

## Launch Interactive UI

```powershell
uvicorn W8D3_PPT_Report_Export.app:app --reload
```

Open `http://127.0.0.1:8000` in your browser to upload a CSV, generate the ~200-word summary, and download the 7-slide visual `.pptx` deck.
