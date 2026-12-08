W6D1: Vanna Setup — NL to SQL on Real Database

1. Project Overview
This project sets up Vanna (`TradeSightVanna(VannaBase)`)connected to a real SQLite Star Schema (`data/tradesight.db`, built from `da_b2b_orders.csv`, `da_customer_profiles.csv`, and `da_product_catalogue.csv`), trains Vanna on table DDLs, domain documentation, and 5 curated Q&A pairs, validates 10 natural language queries against manually authored SQL ground truth, and exposes the service through the CIA FastAPI endpoint `POST /cia/sql-analyst`.

2. Project Structure
text
W6D1_Vanna_NL_to_SQL/
├── data/
│   ├── tradesight.db                  # SQLite Star Schema (gitignored binary)
│   └── vanna_training_store.json      # Local RAG training store (DDL, docs, 5 Q&A)
├── results/
│   ├── nl_query_10_results.txt        # Generated SQL + full output tables for 10 NL queries
│   └── sql_verification_report.md     # 5 training pairs + 10/10 SQL accuracy audit + API check
├── tests/
│   └── test_w6d1_vanna_cia.py         # Pytest unit & FastAPI E2E integration suite
├── logs/
│   ├── w6d1_vanna_log.txt             # Execution log
│   └── cia_interactions_log.md        # CIA Mentor review & interaction log
├── db_setup.py                        # Builds SQLite Star Schema cleanly
├── vanna_service.py                   # VannaBase implementation + SQL validator
├── api.py                             # FastAPI app (`GET /health`, `POST /cia/sql-analyst`)
├── main.py                            # 10-query benchmark, manual verification & report generator
├── requirements.txt
├── README.md
└── .gitignore

3. Setup & Execution (Windows PowerShell)

powershell
cd E:\Cynaris_solutions\W6D1_Vanna_NL_to_SQL
New-Item -ItemType Directory -Force -Path data, results, tests, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile db_setup.py vanna_service.py api.py main.py tests\test_w6d1_vanna_cia.py
python main.py
pytest -v

Live FastAPI Server (`POST /cia/sql-analyst`)
powershell
uvicorn api:app --host 127.0.0.1 port 8000

In another terminal, test the endpoint live:
powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/cia/sql-analyst" -Method Post -ContentType "application/json" -Body '{"question":"Which top 5 destination countries delivered the highest gross profit in INR?","execute":true,"max_rows":5}'

4. CIA Endpoint Contract
-`GET /health`— Returns readiness, database name, and trained Q&A pair count (`5`).
-`POST /cia/sql-analyst`
  - Request: `{"question": "...", "execute": true, "max_rows": 50}`
  - Security: Single read-only `SELECT` / `WITH` enforcement via `validate_read_only_sql`.
  - Response: `question`, `generated_sql`, `generation_mode`, `row_count`, `columns`, `rows`, `summary`, `execution_time_ms`.

5. Verification Results & Evidence (Actual Run)
Executed at `2026-12-06 20:09:04` | Database: `data/tradesight.db` (`1,250` orders, `50` customers, `25` products, `12` countries) | Pytest: `4 passed` (`pytest -v`)

-Vanna Training:`12` total RAG items loaded (`4` table DDLs, `3` domain docs, `5` curated Q&A pairs) into `data/vanna_training_store.json`.
-10 Natural Language Queries Verified (`10/10` PASS):Every NL query (`NL-01` through `NL-10`) generated read-only SQLite SQL matching manual reference SQL output ([results/sql_verification_report.md](results/sql_verification_report.md), [results/nl_query_10_results.txt](results/nl_query_10_results.txt)).
-CIA Endpoint End-to-End Verification:
  - `GET /health` -> `200 OK` (`trained_qa_pairs: 5`, `total_training_items: 12`)
  - `POST /cia/sql-analyst` -> `200 OK` (`5` rows returned in `6.54 ms`)
-Automated Test Suite (`pytest -v`):4 / 4 PASSED(`test_sqlite_star_schema_integrity`, `test_vanna_training_and_10_nl_queries`, `test_read_only_sql_safety_guard`, `test_cia_sql_analyst_endpoint_e2e`).
-CIA Mentor Review Log:See [logs/cia_interactions_log.md](logs/cia_interactions_log.md).

6. PR Progress Note (Ready to Paste)
-Branch:`feat/w6d1-3m-vasanta`
-Summary:Implemented `TradeSightVanna(VannaBase)` connected to `tradesight.db`, trained on 5 Q&A pairs + Star Schema DDLs/docs, manually verified 10/10 NL-to-SQL queries, exposed `POST /cia/sql-analyst` via FastAPI with read-only SQL guards, logged CIA Mentor code review, and verified `4/4` `pytest` integration tests.
