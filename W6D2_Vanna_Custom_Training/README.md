W6D2: Vanna Training — Custom SQL Patterns for Domain Data

1.Project Overview
This project extends Vanna on the TradeSight Indian B2B Export Star Schema(`data/tradesight.db`) by training custom domain SQL patterns:
- Common Table Expressions (`WITH ...`)
- Window functions (`RANK() OVER (PARTITION BY ...)`, `SUM(...) OVER ()`, rolling `AVG(...) OVER (ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)`)
- Domain-specific `CASE WHEN` risk/licensing classifications & RoDTEP export incentive benefit estimation
- Multi-table Star Schema `JOIN`s across `fct_export_orders`, `dim_customers`, and `dim_products`

It trains Vanna on 5 custom SQL pattern Q&A pairs, tests 10 natural language domain queries against manually authored SQL, and exposes `POST /cia/sql-analyst`via FastAPI.

2.Project Structure
text
W6D2_Vanna_Custom_Training/
├── data/
│   ├── tradesight.db                       # SQLite Star Schema (gitignored binary)
│   └── vanna_custom_patterns_store.json    # Trained DDLs, glossary docs, 5 custom Q&A pairs
├── results/
│   ├── nl_query_10_custom_results.txt      # Full SQL + tabular outputs for NL-01..NL-10
│   └── custom_sql_verification_report.md   # 5 training patterns + 10/10 verification report
├── tests/
│   └── test_w6d2_custom_vanna.py           # Pytest unit & FastAPI E2E integration tests
├── logs/
│   ├── w6d2_vanna_log.txt                  # Pipeline execution log
│   └── cia_interactions_log.md             # CIA Mentor pre-commit review log
├── db_setup.py
├── vanna_trainer.py
├── api.py
├── main.py
├── requirements.txt
├── README.md
└── .gitignore

3.Setup & Execution (Windows PowerShell)

powershell
cd E:\Cynaris_solutions\W6D2_Vanna_Custom_Training
New-Item -ItemType Directory -Force -Path data, results, tests, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile db_setup.py vanna_trainer.py api.py main.py tests\test_w6d2_custom_vanna.py
python main.py
pytest -v

Live FastAPI Server (`POST /cia/sql-analyst`)
powershell
.\venv\Scripts\python.exe api.py

Then open http://127.0.0.1:8000/docs (or http://127.0.0.1:8000) in your browser and test **`POST /cia/sql-analyst`.

4.Verification Results & Evidence (Actual Run)

Executed at `2026-12-08 11:59:41` | Database: `data/tradesight.db` (`1,250` orders)

-Vanna Custom Pattern Training:Connected to `data/tradesight.db` and trained on `14` items (`5` DDLs/views, `4` custom domain glossary rules, `5` custom SQL pattern Q&A pairs) stored in `data/vanna_custom_patterns_store.json`.
-10 Custom Domain NL Queries Verified (`10/10` PASS):All 10 queries (`NL-01`–`NL-10`) using CTEs (`WITH`), Window Functions (`RANK()`, `SUM() OVER`, 3-month rolling `AVG()`), `CASE WHEN` rules, and Star Schema `JOIN`s matched manual ground-truth SQL ([results/custom_sql_verification_report.md](results/custom_sql_verification_report.md), [results/nl_query_10_custom_results.txt](results/nl_query_10_custom_results.txt)).
-CIA Endpoint End-to-End Check (`POST /cia/sql-analyst`):
  - `GET /health` -> `200 OK` (`custom_patterns_enabled: True`, `trained_qa_pairs: 5`, `total_training_items: 14`)
  - `POST /cia/sql-analyst` -> `200 OK` (`8` rows returned in `31.43 ms`, patterns: `CTE (WITH)`, `Window Function (OVER)`, `Star Schema JOIN`, `Aggregation (GROUP BY)`)
-CIA Mentor Review Log:See [logs/cia_interactions_log.md](logs/cia_interactions_log.md).

## 5. PR Progress Note (Ready to Paste)
-Branch:`feat/w6d2-3m-vasanta`
-Summary:Trained `TradeSightCustomVanna(VannaBase)` on custom Indian B2B export SQL patterns (CTEs, window functions, `CASE WHEN` licensing/FX buckets, and Star Schema joins), verified `10/10` domain NL queries against manual SQL, exposed `POST /cia/sql-analyst` with SQL pattern & RAG observability (`200 OK`, `8` rows in `31.43 ms`), added `pytest` integration tests, and logged 2 CIA Mentor reviews.
