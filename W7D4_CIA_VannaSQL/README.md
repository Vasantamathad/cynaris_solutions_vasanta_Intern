W7D4: CIA SQL Mode with Vanna

W7D4 adds a Vanna-backed natural-language SQL endpoint to the CIA backend. Vanna is trained with the TradeSight SQLite schema and five question/SQL examples. Generated SQL is parsed, restricted to one read-only query over the approved TradeSight tables, row-capped, and executed against SQLite in read-only mode.

Database and API

The default database is `W6D1_Vanna_NL_to_SQL/data/tradesight.db`. Override it with `CIA_SQLITE_PATH`. The endpoint only allows `dim_countries`, `dim_customers`, `dim_products`, and `fct_export_orders`.

Install the requirements and configure an API key (`OPENAI_API_KEY` or `GEMINI_API_KEY`) used by Vanna:

powershell
python -m pip install -r W7D4_CIA_VannaSQL/requirements.txt
$env:OPENAI_API_KEY = "your-key"
# or reuse GEMINI_API_KEY from W5D1_PandasAI/.env when running main.py

Run the backend from the repository root:

powershell
python -m uvicorn W7D4_CIA_VannaSQL.app:app --reload

Send a request:

powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/cia/sql-analyst `
  -ContentType "application/json" `
  -Body '{"question":"Show realized revenue by destination country"}'

The response contains the generated SQL, result columns, rows, row count, and whether the 500-row response cap was reached. The `/health` endpoint reports whether the database exists and whether Vanna is configured. The API key is read from the environment and is never returned.

Ten query checks

The endpoint tests execute manually reviewed SQL for these natural-language questions against the TradeSight database:

1. What are the top destination countries by realized revenue?
2. Which five customers generated the most gross profit?
3. Show monthly realized revenue for 2025.
4. What is the net foreign-exchange gain or loss by Indian origin port?
5. Compare on-time delivery rates across shipping modes.
6. Which five products generated the most realized revenue?
7. What is the average transit time by destination country?
8. How many flagged orders are there for each compliance issue?
9. Show realized revenue by settlement currency.
10. How many delayed orders were dispatched each month in 2025?

Run the focused checks and live 10-query verification from the repository root:

powershell
python -m pytest W7D4_CIA_VannaSQL/tests/test_sql_analyst.py -v
python W7D4_CIA_VannaSQL/main.py

The automated endpoint tests in `tests/test_sql_analyst.py` use a fixed SQL generator so they run offline without API calls. Running `main.py` initializes live Vanna on `tradesight.db`, trains on the 5 Q&A pairs, executes all 10 queries through `POST /cia/sql-analyst`, compares their outputs against manually reviewed SQL, and saves `reports/vanna_10_queries_report.md` and `reports/vanna_10_queries_results.json`.
