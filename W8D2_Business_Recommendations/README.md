# W8D2: Business Recommendations - AI Narrative from Analytics

Data Analyst Intern 3M - Week 8, Day 2

## Overview

This module converts uploaded CSV datasets into structured business recommendations and an executive narrative:

1. **CSV Upload & 5-Signal Analytics EDA (`POST /cia/csv-upload`):** Parses the CSV with Pandas, stores a temp session copy under `temp_sessions/`, and computes 5 business-lever insights (shipping mode cost vs reliability, customs delay risk, cost structure, currency/port FX leakage, and top corridor concentration).
2. **Groq Narrative & Action Plan (`POST /cia/recommendations`):** Prompts Groq (`llama-3.3-70b-versatile`, with automatic Gemini fallback if `GROQ_API_KEY` is unset) to generate a ~200-word executive narrative plus structured recommendations (`Priority`, `Owner`, `Target KPI`, `Action`).
3. **7-Slide PowerPoint Export (`GET /cia/export-ppt/{session_id}`):** Generates a `.pptx` deck containing 1 title slide + 5 insight slides + 1 AI narrative and action-plan table slide.

## Setup & Verification

```powershell
python -m venv W8D2_Business_Recommendations/.venv
W8D2_Business_Recommendations\.venv\Scripts\Activate.ps1
pip install -r W8D2_Business_Recommendations/requirements.txt
Copy-Item W8D2_Business_Recommendations/.env.example W8D2_Business_Recommendations/.env
python -m pytest W8D2_Business_Recommendations/tests/test_recommendations.py -v
python W8D2_Business_Recommendations/main.py
```

## Launch Interactive UI

```powershell
uvicorn W8D2_Business_Recommendations.app:app --reload
```

Open `http://127.0.0.1:8000` in your browser to upload a CSV, review the 5 analytics insights, generate the ~200-word AI narrative + owner-assigned recommendations, and download the 7-slide `.pptx` presentation.
