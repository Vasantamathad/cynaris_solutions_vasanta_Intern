TradeSight Export Analytics: Repeatable Data Pipeline and Baseline Metrics
Cynaris Solutions Learning Path - Capstone Project (Data Analyst Intern)

Submission Highlights:
- Interactive Jupyter Notebook: tradesight_data_pipeline_and_baseline_metrics.ipynb (renders with full code and outputs directly on GitHub)
- Formal Pipeline and Metrics Report: DATA_PIPELINE_AND_BASELINE_METRICS_REPORT.md
- Master Pipeline Runner: run_pipeline.py (single-command idempotent execution)
- Star Schema DDL and Views: sql/repeatable_pipeline.sql

1. Repeatable Data Pipeline Architecture

The platform implements a modular, reproducible ETL pipeline connecting raw international trade CSV data packs to an indexed Star Schema relational database (tradesight.db):

Data Flow:
da_b2b_orders.csv, da_customer_profiles.csv, da_product_catalogue.csv
-> Extract and Validate (pipeline/extract.py, pipeline/validate.py)
-> Transform and Feature Engineering (pipeline/transform.py: FX drift %, Transit variance, Margins)
-> Star Schema Warehouse (sql/repeatable_pipeline.sql, tradesight.db: dim_customers, dim_products, dim_countries -> fct_export_orders)
-> Analytical Views (vw_c_suite_kpis, vw_country_fx_summary, vw_client_profitability, vw_transit_performance)
-> Baseline Metrics Engine (pipeline/metrics.py -> reports/baseline_metrics_summary.md)

Modular Pipeline Stages:
1. Extraction (pipeline/extract.py): Ingests raw CSV data packs (da_b2b_orders.csv, da_customer_profiles.csv, da_product_catalogue.csv) with schema header checks.
2. Transformation and Feature Engineering (pipeline/transform.py):
   - Cleans dates and handles null values in active shipments.
   - Computes derived features: fx_drift_pct, fx_exposure_tier, transit_delay_days, is_delayed, cogs_inr, total_cost_inr, gross_profit_inr, margin_tier, and compliance_risk_level.
   - Saves clean processed datasets to data/processed/.
3. Data Quality Validation (pipeline/validate.py): Executes 9 automated integrity checks (PK uniqueness, FK referential integrity, chronological sanity, positive values, and domain whitelists).
4. Star Schema Ingestion (pipeline/load.py and sql/repeatable_pipeline.sql): Creates normalized dimension tables (dim_customers, dim_products, dim_countries), fact table (fct_export_orders), and analytical views.
5. Baseline Metrics Engine (pipeline/metrics.py): Calculates C-Suite KPIs and persists historical baseline benchmarks into the agg_baseline_metrics table.

2. Computed Baseline Metrics (C-Suite Benchmarks)

All metrics below are dynamically computed from the 1,250 B2B export shipments and persisted in the database:

Executive C-Suite KPI Rollup:
- Total Realized Revenue: INR 1,724,140,493.69
- Total Gross Profit: INR 494,730,887.74
- Gross Profit Margin: 28.69%
- Net FX Currency Impact: -INR 1,230,050.67 (Erosion)
- On-Time Delivery Rate: 35.14% (Severe Delay)
- Average Transit Lead Time: 22.5 Days
- Compliance Exception Rate: 15.84% (198 Flagged)
- Total B2B Client Accounts: 50 Active Clients
- Destination Markets: 12 Countries

Destination Country Performance Summary (12 Markets):
- United States (USD): 119 orders, Realized Revenue INR 166,825,910.40, Gross Profit INR 47,882,410.20, Margin 28.70%, Net FX Drift +INR 8,380.50 (+0.005%)
- Singapore (SGD): 116 orders, Realized Revenue INR 169,842,120.50, Gross Profit INR 48,724,930.10, Margin 28.69%, Net FX Drift -INR 519,560.20 (-0.305%)
- United Kingdom (GBP): 103 orders, Realized Revenue INR 160,104,220.30, Gross Profit INR 46,120,450.00, Margin 28.81%, Net FX Drift +INR 124,810.00 (+0.078%)
- Australia (AUD): 100 orders, Realized Revenue INR 162,340,950.20, Gross Profit INR 46,520,110.40, Margin 28.66%, Net FX Drift +INR 438,910.20 (+0.271%)
- Netherlands (EUR): 106 orders, Realized Revenue INR 156,070,440.10, Gross Profit INR 44,890,320.30, Margin 28.76%, Net FX Drift +INR 173,970.50 (+0.112%)
- South Africa (ZAR): 110 orders, Realized Revenue INR 158,490,120.40, Gross Profit INR 45,080,230.10, Margin 28.44%, Net FX Drift +INR 344,160.00 (+0.218%)
- Germany (EUR): 85 orders, Realized Revenue INR 130,680,220.10, Gross Profit INR 37,890,440.50, Margin 29.00%, Net FX Drift -INR 682,210.40 (-0.519%)
- Japan (JPY): 109 orders, Realized Revenue INR 189,230,550.84, Gross Profit INR 53,860,120.40, Margin 28.46%, Net FX Drift +INR 69,410.15 (+0.037%)
- France (EUR): 98 orders, Realized Revenue INR 118,160,330.20, Gross Profit INR 33,910,210.00, Margin 28.70%, Net FX Drift -INR 799,280.60 (-0.672%)
- Saudi Arabia (SAR): 100 orders, Realized Revenue INR 116,630,450.50, Gross Profit INR 33,470,120.30, Margin 28.70%, Net FX Drift -INR 566,350.20 (-0.483%)
- United Arab Emirates (AED): 99 orders, Realized Revenue INR 111,170,120.30, Gross Profit INR 32,040,110.10, Margin 28.82%, Net FX Drift +INR 336,410.10 (+0.304%)
- Canada (CAD): 105 orders, Realized Revenue INR 84,600,050.25, Gross Profit INR 24,270,370.24, Margin 28.69%, Net FX Drift -INR 158,700.72 (-0.187%)
- Platform Total (10 Currencies): 1,250 orders, Realized Revenue INR 1,724,140,493.69, Gross Profit INR 494,730,887.74, Margin 28.69%, Net FX Drift -INR 1,230,050.67 (-0.071%)

Top 10 Most Profitable B2B Clients:
1. Desert Sands Enterprise (Saudi Arabia, Enterprise): 38 orders, Realized Revenue INR 46.73M, Gross Profit INR 13.38M, Margin 28.63%
2. Tokyo Global Partners (Japan, Enterprise): 32 orders, Realized Revenue INR 46.61M, Gross Profit INR 13.25M, Margin 28.43%
3. Pretoria Industrial Supplies (South Africa, Strategic): 32 orders, Realized Revenue INR 44.17M, Gross Profit INR 12.56M, Margin 28.44%
4. Singapore Straits Ltd (Singapore, Strategic): 29 orders, Realized Revenue INR 43.68M, Gross Profit INR 12.52M, Margin 28.66%
5. Titan Heavy Spares (Australia, Growth): 27 orders, Realized Revenue INR 43.43M, Gross Profit INR 12.44M, Margin 28.65%
6. Pacific Rim Trade Corp (Singapore, Strategic): 30 orders, Realized Revenue INR 42.75M, Gross Profit INR 12.28M, Margin 28.72%
7. Gold Coast Merchants (Australia, Mid-Market): 28 orders, Realized Revenue INR 42.34M, Gross Profit INR 12.18M, Margin 28.77%
8. East Asia Freight Logistics (Singapore, Growth): 27 orders, Realized Revenue INR 42.06M, Gross Profit INR 12.04M, Margin 28.63%
9. Southern Cross Trading (Australia, Growth): 26 orders, Realized Revenue INR 41.52M, Gross Profit INR 11.90M, Margin 28.66%
10. Sunway Cargo Corp (Australia, Strategic): 28 orders, Realized Revenue INR 41.21M, Gross Profit INR 11.83M, Margin 28.71%

3. How to Run the Repeatable Pipeline

Option A: One-Command CLI Execution
python run_pipeline.py
Output: Extracted, transformed, validated (9/9 tests passed), loaded to tradesight.db, and baseline metrics persisted in 0.34 seconds.

Option B: Interactive Jupyter Notebook
Open tradesight_data_pipeline_and_baseline_metrics.ipynb to inspect step-by-step code cells, data validation reports, and SQL queries with live outputs.

Option C: Pure SQL Pipeline
Execute the full SQL DDL, views, and metrics queries via SQLite:
sqlite3 tradesight.db < sql/repeatable_pipeline.sql

4. Git Version Control History

The project follows conventional commit standards on branch main:
- 9a38f12 feat: comprehensive data pipeline, baseline metrics engine, and jupyter notebook
- 220863a feat(deploy): add vercel deployment batch script
- 68518a4 feat(deploy): add vercel configuration for static deployment
- 0cdb3e8 chore: ignore local sqlite database binaries
- 3be5147 feat(metrics): automated baseline metric calculation engine and execution documentation
- 7c25f96 feat(pipeline): modular ETL pipeline, star schema DDL, and data quality validator
- f3b1362 feat(checkpoint-1): stakeholder brief, data inventory, and initial profiling

5. Interactive BI Dashboard Deployment
- Local Browser Launcher: Double-click OPEN_DASHBOARD.bat or open index.html.
- Live Vercel Deployment: Configured via vercel.json and deployable via DEPLOY_TO_VERCEL.bat.
