W6D3: Apache Superset — BI Dashboard from SQL Results

1.Project Overview
This project sets up Apache Superset locally with Docker Compose alongside a seeded PostgreSQL (`tradesight_bi`) and SQLite (`data/tradesight.db`)data source built from the TradeSight Indian B2B Export dataset, executes 5 BI analytical SQL queries(`Bar`, `Line`, `Pie`, `Metric`, `Table`), exports reproducible dashboard PNGs (`v1` and `v2`), and documents colleague feedback plus dashboard improvements.

2.Project Structure
text
W6D3_Apache_Superset_BI/
├── sql/
│   ├── 01_bar_category_revenue.sql
│   ├── 02_line_monthly_revenue.sql
│   ├── 03_pie_currency_share.sql
│   ├── 04_metric_kpis.sql
│   └── 05_table_port_sla_summary.sql
├── results/
│   ├── sql_results/                        # CSV output of each of the 5 BI SQL queries
│   ├── bi_sql_summary.md                   # Tabular markdown summary of all 5 queries
│   ├── feedback_and_improvement.md         # Colleague review notes & v1 -> v2 improvements
│   ├── tradesight_bi_dashboard_v1.png      # Initial 5-chart dashboard PNG
│   └── tradesight_bi_dashboard_v2_improved.png  # Improved 5-chart dashboard PNG
├── tests/
│   └── test_w6d3_bi_dashboard.py
├── logs/
│   └── w6d3_bi_log.txt
├── docker-compose.yml                      # Apache Superset 4.0.2 + PostgreSQL 15 Compose stack
├── superset_config.py                      # Enables cross-filters, Jinja, and SQLite URI support
├── main.py                                 # Seeds DBs, runs 5 BI SQL queries, exports v1 & v2 PNGs
├── requirements.txt
├── README.md
└── .gitignore

3.Part A — Python SQL Verification & PNG Dashboard Export (PowerShell)

powershell
cd E:\Cynaris_solutions\W6D3_Apache_Superset_BI
New-Item -ItemType Directory -Force -Path data, sql, results, results\sql_results, tests, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile main.py tests\test_w6d3_bi_dashboard.py
python main.py
pytest -v

4.Part B — Apache Superset Local Setup (Docker Desktop)

Make sure `python main.py` has been run at least once so `data/init_postgres.sql` is generated before starting Docker:

powershell
cd E:\Cynaris_solutions\W6D3_Apache_Superset_BI
docker compose up -d

1.Wait ~60 seconds for Superset initialization (`superset db upgrade`, admin creation, `superset init`), then open http://localhost:8088 (login: `admin` / `admin`).
2.Connect the pre-seeded PostgreSQL database (Settings → Database Connections → + Database → PostgreSQL):
   -SQLAlchemy URI:`postgresql+psycopg2://analytics:analytics@analytics_db:5432/tradesight_bi`
   (Optional SQLite URI allowed via `superset_config.py`: `sqlite:////app/tradesight_data/tradesight.db`)
3.Open SQL → SQL Lab, paste each query from `sql/01_*.sql` through `sql/05_*.sql`, click Save Dataset / Create Chart for each visualization (`Bar`, `Line`, `Pie`, `Big Number`, `Table`), assemble your Dashboard, and click → Download → Download as Image (PNG).
4.Stop Docker cleanly when finished:
   powershell
   docker compose down

## 5. Verification Results & Colleague Feedback (Actual Run)

*Verified execution (`2026-12-09 15:27:37`) | Source: `data/tradesight.db` (`1,250` orders) & `data/init_postgres.sql` | `pytest -v`: `2 passed`*

- **Executive KPIs (`04_metric_kpis.sql`):** `1,250` orders, `INR 172.41 Cr` realized revenue, `INR 49.47 Cr` gross profit (`30.39%` avg margin), `INR -12.30 Lakhs` net FX impact, and `35.14%` on-time delivery SLA.
- **Category Leader (`01_bar_category_revenue.sql`):** `Engineering Goods` (`INR 98.11 Cr`, `27.87%` avg margin); highest avg margin in `Agri & Spices` (`32.05%`).
- **Currency Concentration (`03_pie_currency_share.sql`):** `EUR` led revenue (`INR 40.49 Cr`, `23.5%` share) but caused `INR -13.08 Lakhs` net FX drag.
- **Operational Bottleneck (`05_table_port_sla_summary.sql`):** `Kattupalli Port (INKAT)` recorded the highest compliance exception rates (`17.51%` Sea Freight, `17.11%` Air Cargo).
- **Colleague Feedback & Dashboard v2 Improvement:** Documented in [results/feedback_and_improvement.md](results/feedback_and_improvement.md), comparing [results/tradesight_bi_dashboard_v1.png](results/tradesight_bi_dashboard_v1.png) against [results/tradesight_bi_dashboard_v2_improved.png](results/tradesight_bi_dashboard_v2_improved.png).

## 6. PR Progress Note (Ready to Paste)
- **Branch:** `feat/w6d3-3m-vasanta`
- **Summary:** Configured local Apache Superset Docker Compose (`docker-compose.yml`, `superset_config.py`) with pre-seeded TradeSight PostgreSQL (`data/init_postgres.sql`) and SQLite datasets, authored and verified 5 BI SQL queries (`Bar`, `Line`, `Pie`, `Metric`, `Table`), exported v1 and colleague-feedback-improved v2 PNG dashboards (`results/feedback_and_improvement.md`), and verified `pytest -v`.
