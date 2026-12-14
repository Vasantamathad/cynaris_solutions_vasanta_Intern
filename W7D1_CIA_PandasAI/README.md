W7D1: CIA Data Analyst Mode — CSV Upload + PandasAI Queries

Track:Data Analyst Intern 3M | Week 7, Day 1

1.Core Concept & Indian Enterprise Relevance

-Why it exists:Business teams, operations managers, and founders regularly export ad-hoc spreadsheets (CSV/Excel) and need immediate answers without waiting on a BI engineer to write SQL/Pandas scripts or build a dashboard.
-Problem it solves:Converts uploaded CSV files into an interactive natural-language Data Analyst(`POST /cia/csv-upload` -> `POST /cia/pandasai-query`), while enforcing input validation, audit logging on failures, and accuracy verification against deterministic Pandas calculations.
-Indian industry context:Indian IT services firms (Infosys, TCS), D2C brands, fintechs, and B2B exporters use conversational analytics over GST/invoice CSVs, shipment logs, and SKU exports—while keeping manual Pandas/SQL verification for financial sign-off where LLM code generation can misinterpret rounding, nulls, or currency columns.

2.Folder Structure
text
W7D1_CIA_PandasAI/
├── .env.example                # API key & dataset config template
├── analyst_engine.py           # CSV validator, PandasAI runner, manual Pandas ground truth
├── app.py                      # FastAPI service (/cia/csv-upload, /cia/pandasai-query, /cia/errors)
├── error_logger.py             # Dual logger -> logs/cia_pandasai.log & logs/query_errors.jsonl
├── main.py                     # Runs 10 NL queries, 3 Pandas comparisons & error-handling probes
├── requirements.txt            # Dependencies
├── README.md                   # Documentation
└── tests/
    └── test_cia_pandasai.py    # Offline unit & FastAPI integration tests

3.Setup & Execution

Install Dependencies
powershell
pip install -r W7D1_CIA_PandasAI/requirements.txt

Configure LLM Key
Copy `W7D1_CIA_PandasAI/.env.example` to `W7D1_CIA_PandasAI/.env` and set one key:
-`PANDASAI_API_KEY` (`LLM_PROVIDER=pandasai`), or
-`OPENAI_API_KEY` (`LLM_PROVIDER=openai`), or
-`GEMINI_API_KEY` (`LLM_PROVIDER=gemini`)

Run 10 Natural-Language Queries + 3 Pandas Comparisons + Error Probes
Uses the real Indian B2B export dataset `../da_b2b_orders.csv` (1,250 shipments from Chennai, Kattupalli, and Ennore ports):
powershell
python W7D1_CIA_PandasAI/main.py

Generated outputs:
-`W7D1_CIA_PandasAI/reports/pandasai_vs_manual_comparison.md`
-`W7D1_CIA_PandasAI/reports/query_run_results.json`
-`W7D1_CIA_PandasAI/logs/cia_pandasai.log`
-`W7D1_CIA_PandasAI/logs/query_errors.jsonl`

Run the CIA FastAPI Server
powershell
uvicorn W7D1_CIA_PandasAI.app:app reload

Endpoints:
-`POST /cia/csv-upload` — Upload any `.csv` file and receive a `session_id` + schema preview.
-`POST /cia/pandasai-query` — Ask natural-language questions against `session_id`.
-`GET /cia/errors` — Inspect structured query/upload error logs.

Run Automated Tests
powershell
python -m pytest W7D1_CIA_PandasAI/tests/test_cia_pandasai.py -v

