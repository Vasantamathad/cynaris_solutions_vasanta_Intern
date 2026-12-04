W5D5: Week 5 Project — AI-Powered EDA on Indian Business Dataset

1. Project Overview
This capstone project unifies all Week 5 tools (`DuckDB`, `Polars`, `SweetViz`, `Matplotlib/Seaborn`, and `AI-Powered Natural Language Q&A`) on the Indian B2B Export Operations dataset (`da_b2b_orders.csv`, `da_customer_profiles.csv`, and `da_product_catalogue.csv`), producing an enriched analytical table, visual executive dashboards, automated data quality profiles, and verified business insights.

2. Project Structure
text
W5D5_AI_Powered_EDA/
├── data/
│   └── indian_b2b_export_enriched.csv
├── results/
│   ├── charts/
│   │   ├── 01_revenue_profit_by_category.png
│   │   ├── 02_fx_gain_loss_by_currency.png
│   │   ├── 03_delivery_compliance_by_port.png
│   │   └── 04_client_tier_region_heatmap.png
│   ├── ai_eda_executive_report.md
│   ├── ai_eda_qa_summary.md
│   ├── data_quality_profile.csv
│   └── sweetviz_indian_b2b_report.html
├── tests/
│   └── test_eda_pipeline.py
├── logs/
│   └── ai_eda_log.txt
├── main.py
├── requirements.txt
├── README.md
└── .gitignore

3. Setup & Execution (Windows PowerShell)

```powershell
cd E:\Cynaris_solutions\W5D5_AI_Powered_EDA
New-Item -ItemType Directory -Force -Path data, results, results\charts, tests, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile main.py tests\test_eda_pipeline.py
python main.py
pytest -v

4. The 5 Business Questions Answered
1. Q1: Which product category generates the highest realized revenue (INR) and highest average profit margin (%)?
2. Q2: How much net FX gain/loss (INR) occurred across settlement currencies, and which currency caused the largest loss?
3. Q3: What are the late-delivery and compliance exception rates across Indian origin ports?
4. Q4: Which top 5 destination countries and client tiers drive the highest gross profit (INR)?
5. Q5: How do Sea Freight and Air Cargo compare on transit days, shipping cost %, and profit margin %?

5. Execution Summary & Key Findings (Actual Run)

Executed at `2026-12-03 20:10:41` | Enriched Dataset: `data/indian_b2b_export_enriched.csv` (`1,250` rows, `53` columns) | Tests: `3 passed` (`pytest -v`)

Portfolio KPIs & Insights
- Portfolio Scale: `1,250` orders, `INR 172.41 Cr` realized revenue, `INR 49.47 Cr` gross profit (`30.39%` average margin), `0` duplicate `order_id`s, and `66` (`5.28%`) undelivered orders (`actual_delivery_date` / `transit_days` / `delivery_delay_days` nulls).
- Category Leaders: `Engineering Goods` generated the highest revenue (`INR 98.11 Cr`, `27.87%` avg margin), while `Agri & Spices` delivered the highest average margin (`32.05%`, `INR 11.17 Cr` revenue).
- FX Impact: Net FX variance across all currencies was `INR -12.30 Lakhs` — `EUR` had the largest loss (`INR -13.08 Lakhs` across `289` orders), whereas `AUD` had the largest gain (`INR 4.39 Lakhs` across `100` orders).
- Port Reliability & Compliance: `66.72%` of shipments missed on-time delivery and `15.84%` had compliance exceptions; `Kattupalli Port (INKAT)` recorded the highest late/hold share (`67.80%`) and exception rate (`17.43%`).
- Top Profit Segment & Freight Trade-off: `South Africa` (`Tier 2 - Enterprise`) led gross profit (`INR 363.94 Lakhs`). `Air Cargo` averaged `7.02` transit days (`11.21%` shipping cost, `27.83%` margin) vs `25.80` transit days (`5.06%` shipping cost, `30.94%` margin) for `Sea Freight`.

Visual & Report Artifacts Generated
- Interactive SweetViz report: [results/sweetviz_indian_b2b_report.html](results/sweetviz_indian_b2b_report.html)
- Executive charts: [results/charts/](results/charts/) (`01_revenue_profit_by_category.png`, `02_fx_gain_loss_by_currency.png`, `03_delivery_compliance_by_port.png`, `04_client_tier_region_heatmap.png`)
- Markdown reports & audit CSV: [results/ai_eda_executive_report.md](results/ai_eda_executive_report.md), [results/ai_eda_qa_summary.md](results/ai_eda_qa_summary.md), [results/data_quality_profile.csv](results/data_quality_profile.csv)
