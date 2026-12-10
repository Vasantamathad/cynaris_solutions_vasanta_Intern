# W6D5: Week 6 Project — NL SQL Dashboard on CRM Data

## 1. Project Overview
This Week 6 capstone combines **Vanna NL-to-SQL (`IndianCRMVanna`)**, an **interactive FastAPI CRM Dashboard (`/dashboard`)**, **`POST /cia/sql-analyst`**, and a **5-panel CRM Dashboard PNG export** backed by an Indian B2B CRM Star Schema (`15` reps, `200` accounts, `1,500` deals, `3,000` activities in `data/indian_crm.db`).

## 2. Project Structure
```text
W6D5_CRM_NL_SQL_Dashboard/
├── data/
│   ├── indian_crm.db                         # CRM Star Schema SQLite DB (gitignored binary)
│   ├── init_postgres_crm.sql                 # PostgreSQL seed for Superset Docker
│   └── vanna_crm_store.json                  # Vanna RAG training store (5 CRM Q&A + DDLs + docs)
├── results/
│   ├── crm_datasets/                         # 10 CRM query CSV exports
│   ├── nl_query_10_crm_results.txt           # Full outputs for 10 CRM NL queries
│   ├── crm_sql_verification_report.md        # 5 CRM training pairs + 10/10 verification report
│   └── crm_nl_sql_dashboard.png              # 5-chart Indian CRM Executive Dashboard PNG
├── tests/
│   └── test_w6d5_crm_dashboard.py
├── logs/
│   └── w6d5_crm_log.txt
├── crm_db_setup.py
├── vanna_crm.py
├── api.py
├── main.py
├── requirements.txt
├── README.md
└── .gitignore
```

## 3. Setup & Execution (Windows PowerShell)

```powershell
cd E:\Cynaris_solutions\W6D5_CRM_NL_SQL_Dashboard
New-Item -ItemType Directory -Force -Path data, results, results\crm_datasets, tests, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile crm_db_setup.py vanna_crm.py api.py main.py tests\test_w6d5_crm_dashboard.py
python main.py
pytest -v
```

### Live Interactive CRM NL-SQL Dashboard & CIA Endpoint
```powershell
.\venv\Scripts\python.exe api.py
```
- **Interactive CRM Dashboard UI:** http://127.0.0.1:8000/dashboard (or http://127.0.0.1:8000)
- **Swagger API (`POST /cia/sql-analyst`):** http://127.0.0.1:8000/docs

## 4. Verification Results & CRM KPIs (Actual Run)

*Executed at `2026-12-10 21:04:30` | Database: `data/indian_crm.db` (`1,500` deals, `200` accounts, `15` reps, `3,000` activities)*

- **Vanna Training:** `14` items loaded (`5` table/view DDLs, `4` CRM glossary rules, `5` CRM Q&A pairs) into [data/vanna_crm_store.json](data/vanna_crm_store.json).
- **10 CRM NL Queries Verified (`10/10` PASS):** All 10 queries (`NL-01`–`NL-10`) matched manual SQLite reference SQL and exported CSVs under `results/crm_datasets/` ([results/crm_sql_verification_report.md](results/crm_sql_verification_report.md), [results/nl_query_10_crm_results.txt](results/nl_query_10_crm_results.txt)).
- **CIA Endpoint & Interactive Dashboard:**
  - `GET /health` → `200 OK` (`trained_qa_pairs: 5`, `total_training_items: 14`)
  - `GET /dashboard` → `200 OK` (`text/html` interactive CRM NL-to-SQL dashboard)
  - `POST /cia/sql-analyst` → `200 OK` (`7` rows, recommended chart: `funnel_bar`, top industry: `SaaS` at `59.06%` win rate)
- **CRM Portfolio KPIs (`results/crm_nl_sql_dashboard.png`):** `1,500` total deals, `INR 77.11 Cr` open pipeline, `INR 71.85 Cr` closed-won revenue (`59.49%` win rate), `59.3` days avg sales cycle; top rep `Sneha Iyer` (`100.76%` quota attainment).

## 5. PR Progress Note (Ready to Paste)
- **Branch:** `feat/w6d5-3m-vasanta`
- **Summary:** Built the Week 6 Capstone NL SQL Dashboard on Indian B2B CRM Data (`crm_reps`, `crm_accounts`, `crm_deals`, `crm_activities`, `vw_crm_pipeline_kpis`), trained `IndianCRMVanna(VannaBase)` on 5 CRM Q&A pairs, verified `10/10` CRM NL-to-SQL queries against manual SQL, exposed `POST /cia/sql-analyst` + interactive HTML `/dashboard`, exported 10 CRM CSVs and `results/crm_nl_sql_dashboard.png`, and added `pytest` integration coverage.
