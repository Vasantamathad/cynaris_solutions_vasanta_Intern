# W8D1: Executive Summary Generation via Groq from Data Insights

Data Analyst Intern 3M - Week 8, Day 1

## Core Concept & Indian Industry Relevance

Analytics teams often spend hours turning raw EDA numbers into executive-ready narratives and slide decks. Combining automated Pandas EDA, fast LLM inference via Groq (`llama-3.3-70b-versatile`), and programmatic PowerPoint export (`python-pptx`) compresses that workflow into seconds:

- **Upload CSV -> Pandas EDA:** Extracts 5 structured insights directly from the data.
- **Groq Prompt:** Synthesizes those exact 5 insights into a ~200-word executive summary and 3 action items.
- **PowerPoint Export:** Generates a 7-slide `.pptx` deck (1 title slide + 5 insight slides + 1 recommendation slide).

## Endpoints & UI

- `GET /` - Interactive frontend (`static/index.html`) for CSV upload, viewing 5 insights, generating the Groq summary, and downloading the `.pptx` deck.
- `POST /cia/csv-upload` - Parses CSV with Pandas, saves a temp file in `temp_sessions/`, and returns 5 EDA insights.
- `POST /cia/exec-summary` - Calls Groq API with the 5 insights to return a ~200-word executive summary + 3 recommendations.
- `GET /cia/export-ppt/{session_id}` - Streams the generated 7-slide `.pptx` presentation.

## Setup & Execution

1. Create and activate the virtual environment and install dependencies:

```powershell
python -m venv W8D1_Groq_ExecSummary/.venv
W8D1_Groq_ExecSummary\.venv\Scripts\Activate.ps1
pip install -r W8D1_Groq_ExecSummary/requirements.txt
```

2. Add your Groq API key (`https://console.groq.com/keys`):

```powershell
Copy-Item W8D1_Groq_ExecSummary/.env.example W8D1_Groq_ExecSummary/.env
# Paste GROQ_API_KEY=... inside W8D1_Groq_ExecSummary/.env
```

3. Run automated tests and the full live E2E pipeline:

```powershell
python -m pytest W8D1_Groq_ExecSummary/tests/test_exec_summary.py -v
python W8D1_Groq_ExecSummary/main.py
```

4. Launch the interactive frontend:

```powershell
uvicorn W8D1_Groq_ExecSummary.app:app --reload
```

## Viva Notes

- **What was built today & key decisions:** Built a modular pipeline separating deterministic Pandas EDA (`extract_5_eda_insights`) from LLM narrative generation (`default_groq_caller`) and deterministic PowerPoint rendering (`build_exec_ppt`). Pre-computing numbers in Pandas prevents LLM hallucination on sums, margins, and percentages.
- **Hardest problem & solution:** Ensuring the generated executive summary stayed concise (~200 words) while fitting cleanly into PowerPoint shapes without text overflow. Fixed by enforcing explicit word-range instructions (`180-220 words`) + a `RECOMMENDATIONS:` separator in the prompt, and parsing them into a split two-column layout on Slide 7.
- **With one more day:** Add embedded Matplotlib/Plotly chart PNGs onto each of the 5 insight slides and support multi-file dataset comparisons.
