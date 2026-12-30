TradeSight Export Analytics: Repeatable Data Pipeline and Baseline Metrics Report
Cynaris Solutions Learning Path - Capstone Project (Data Analyst Intern)
Submission Artifact: Data Engineering Pipeline, Baseline Metrics and Version Control

1. Executive Summary

This deliverable fulfills the core requirements for the Data Engineering and Baseline Analytics Milestone of the TradeSight Export Analytics platform:
1. Repeatable Data Pipeline (Python and SQL): A modular, automated ETL architecture that handles raw data extraction, feature engineering (38 attributes), automated data quality validation (9/9 tests passed), and idempotent loading into a production SQLite Star Schema data warehouse (tradesight.db).
2. Computed Baseline Metrics: Complete mathematical calculation and persistence of the 10 core C-Suite baseline KPIs, 12-country export performance breakdown, client profitability rankings, transit lead times, and compliance exception distributions.
3. Execution Traceability and Version Control: Version-controlled git repository with conventional commits, a live Jupyter Notebook (tradesight_data_pipeline_and_baseline_metrics.ipynb), a master runner (run_pipeline.py), and an interactive BI dashboard (index.html).

2. Pipeline Architecture and Modular Design

Data Flow:
da_b2b_orders.csv, da_customer_profiles.csv, da_product_catalogue.csv
-> Extract and Validate (pipeline/extract.py, pipeline/validate.py)
-> Transform and Feature Engineering (pipeline/transform.py: FX drift %, Transit variance, Margins)
-> Star Schema Warehouse (sql/repeatable_pipeline.sql, tradesight.db: dim_customers, dim_products, dim_countries -> fct_export_orders)
-> Analytical Views (vw_c_suite_kpis, vw_country_fx_summary, vw_client_profitability, vw_transit_performance)
-> Baseline Metrics Engine (pipeline/metrics.py -> reports/baseline_metrics_summary.md)

Module Responsibilities:
- Pipeline Runner (run_pipeline.py): Master CLI entry point; triggers extraction, transformation, validation, loading, and metric rollups sequentially.
- Extraction (pipeline/extract.py): Ingests 1,250 raw order records, 50 client profiles, and 25 product catalogue entries with schema type checking.
- Transformation (pipeline/transform.py): Standardizes dates, handles null values in active pipeline shipments, and engineers 8 or more derived features (transit_delay_days, fx_drift_pct, fx_exposure_tier, margin_tier, compliance_risk_level). Saves cleaned datasets to data/processed/.
- Data Quality Validation (pipeline/validate.py): Executes an automated 9-test data quality suite (PK uniqueness, FK referential integrity, chronological sanity, positive currency/quantities, domain whitelists).
- Star Schema Loader (pipeline/load.py): Connects to tradesight.db, creates normalized dimensions (dim_customers, dim_products, dim_countries) and fact table (fct_export_orders), and builds analytical views.
- Metrics Engine (pipeline/metrics.py): Calculates C-Suite KPIs, persists benchmark metrics to agg_baseline_metrics, and generates plain text/JSON reports.

3. Computed Baseline Metrics (Official C-Suite Benchmarks)

All metrics below have been dynamically computed from the 1,250 B2B export shipments and persisted in the SQLite warehouse table agg_baseline_metrics:

3.1 Executive C-Suite KPI Rollup
- Total Realized Revenue: INR 1,724,140,493.69
- Total Gross Profit: INR 494,730,887.74
- Gross Profit Margin: 28.69%
- Net FX Currency Impact: -INR 1,230,050.67 (Erosion)
- On-Time Delivery Rate: 35.14% (Severe Delay)
- Average Transit Lead Time: 22.5 Days
- Compliance Exception Rate: 15.84% (198 Flagged)
- Total B2B Client Accounts: 50 Active Clients
- Destination Markets: 12 Countries

Additional KPI Details:
- Gross Revenue Booked: INR 1,725,370,544.36 (Contracted value at order booking).
- Realized Revenue in INR: INR 1,724,140,493.69 (Realized value upon payment settlement).
- Net Realized FX Variance: -INR 1,230,050.67 (Unhedged currency drift across 10 global settlement currencies).
- Total Landed Costs: INR 1,229,409,605.95 (COGS: 78.4%, Shipping Freight: 19.8%, Customs Handling: 1.8%).
- Gross Profit: INR 494,730,887.74 (Realized margin: 28.69%).
- On-Time Delivery Rate (OTD%): 35.14% (Air Cargo: 34.5% OTD vs Sea Freight: 35.3% OTD).
- Average Transit Lead Time: 22.5 Days (Air Cargo: 7.0 days vs Sea Freight: 25.8 days).
- Compliance Exception Frequency: 15.84% (198 of 1,250 shipments faced regulatory holds, adding an average delay of +7.6 days).

3.2 12-Country Performance and Currency (FX) Volatility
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
- Total / Overall (10 Currencies): 1,250 orders, Realized Revenue INR 1,724,140,493.69, Gross Profit INR 494,730,887.74, Margin 28.69%, Net FX Drift -INR 1,230,050.67 (-0.071%)

3.3 Top 10 Most Profitable B2B Clients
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

3.4 Compliance Exception Risk Register
- None (Compliant): Severity Compliant, 1,052 orders (84.16%), Avg Delay 0.0 days, Baseline cost
- Customs Inspection Hold: Severity Critical, 40 orders (3.20%), Avg Delay 8.3 days, +INR 6,000 per shipment
- HS Code Discrepancy: Severity Moderate, 37 orders (2.96%), Avg Delay 7.4 days, +INR 6,000 per shipment
- Fumigation / Phytosanitary Delay: Severity Moderate, 34 orders (2.72%), Avg Delay 7.3 days, +INR 6,000 per shipment
- Documentation Incomplete: Severity High, 32 orders (2.56%), Avg Delay 8.1 days, +INR 6,000 per shipment
- Tariff Rate Query: Severity Low, 30 orders (2.40%), Avg Delay 6.8 days, +INR 6,000 per shipment
- Country Sanctions Screening: Severity Critical, 25 orders (2.00%), Avg Delay 7.8 days, +INR 6,000 per shipment
- Total Flagged Exceptions: Action Required, 198 orders (15.84%), Avg Delay 7.6 days, INR 1,188,000 extra

4. How to Execute the Pipeline

Method A: Execute Master Pipeline via CLI
Run in the repository root:
python run_pipeline.py

Terminal Output Summary:
- EXTRACT: Customers 50 records (12 columns), Products 25 records (9 columns), Orders 1250 records (31 columns)
- TRANSFORM: Cleaned orders enriched 1250 records (38 features) saved to ./data/processed
- VALIDATE: 9/9 passed, Status SUCCESS
- LOAD: dim_countries 12, dim_customers 50, dim_products 25, fct_export_orders 1250 in ./tradesight.db
- METRICS: Persisted to agg_baseline_metrics and generated reports in 0.34s

Method B: View Interactive Jupyter Notebook
Open tradesight_data_pipeline_and_baseline_metrics.ipynb in VS Code, JupyterLab, or GitHub to inspect the code cells, data validation reports, and SQL queries with live execution outputs.

Method C: Execute Pure SQL Pipeline
Execute sql/repeatable_pipeline.sql in any SQL client (e.g., DB Browser for SQLite):
sqlite3 tradesight.db < sql/repeatable_pipeline.sql

5. Version Control and Git Commit History

Semantic commits tracking pipeline components:
- 220863a feat(deploy): add vercel deployment batch script
- 68518a4 feat(deploy): add vercel configuration for static deployment
- 0cdb3e8 chore: ignore local sqlite database binaries
- 3be5147 feat(metrics): automated baseline metric calculation engine and execution documentation
- 7c25f96 feat(pipeline): modular ETL pipeline, star schema DDL, and data quality validator
- f3b1362 feat(checkpoint-1): stakeholder brief, data inventory, and initial profiling

Remote Repository URL: https://github.com/Vasantamathad/CYNARIS-PROJECT
Branch: main (clean working tree, fully synced).
