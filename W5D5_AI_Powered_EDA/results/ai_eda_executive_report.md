W5D5: Week 5 Capstone Report — AI-Powered EDA on Indian B2B Export Dataset

Generated At: 2026-12-03 20:10:41 | Enriched Dataset: `data/indian_b2b_export_enriched.csv` (`1,250` rows, `53` columns)

1. Architecture & Week 5 Stack Integration
| Stage | Tooling | Role in Pipeline |
|---|---|---|
| Data Join & Feature Engineering | DuckDB + Polars | Joined `da_b2b_orders.csv`, `da_customer_profiles.csv`, and `da_product_catalogue.csv`; engineered `delivery_delay_days`, `total_weight_kg`, `shipping_cost_pct`, and SLA/compliance flags. |
| Automated Visual EDA | SweetViz + Matplotlib/Seaborn | SweetViz status: Generated cleanly at `results/sweetviz_indian_b2b_report.html`; exported 4 business charts under `results/charts/`. |
| AI-Powered NL Q&A | DuckDB Verification + Deterministic Analytical Engine (Offline-Safe Fallback) | Answered 5 executive business questions with verified tables and synthesized strategic recommendations. |

2. Data Quality Audit Summary
- Total Rows: `1,250` | Total Columns: `53`
- Duplicate `order_id` Count:`0`
- Columns Containing Nulls: `3` (see `results/data_quality_profile.csv`)

3. Top Executive Insights & Recommendations
- Portfolio Scale: Across `1,250` Indian B2B export orders, realized revenue reached `INR 172.41 Cr` with `INR 49.47 Cr` gross profit (`30.39%` average margin).
- Category Leadership vs Margin: `Engineering Goods` led total revenue (`INR 98.11 Cr`), whereas `Agri & Spices` achieved the highest average margin (`32.05%`).
- FX Risk Exposure: Portfolio net FX variance stood at `INR -12.30 Lakhs`. `EUR` recorded the largest drag (`INR -13.08 Lakhs`), while `AUD` performed best (`INR 4.39 Lakhs`).
- Port SLA & Compliance Bottlenecks: `66.72%` of shipments missed on-time delivery and `15.84%` triggered compliance exceptions; `Kattupalli Port (INKAT)` showed the highest delay/hold share (`67.80%`).
- Top Profit Pocket & Freight Trade-off: `South Africa` (Tier 2 - Enterprise) led gross profit (`INR 363.94 Lakhs`). Air Cargo cut average transit to `7.02` days vs `25.80` days for Sea Freight, at higher freight cost (`11.21%` vs `5.06%` of realized value).
- Actionable Recommendations: (1) Hedge receivables in negative-FX currencies (`EUR`) using forward contracts; (2) Audit pre-dispatch customs documentation at `Kattupalli Port (INKAT)` to reduce hold delays; (3) Restrict Air Cargo to high-margin or urgent SLA orders where freight cost % stays below margin cushion.

4. Analytical Query Results (Q1–Q5)
Q1: Which product category generates the highest realized revenue (INR) and highest average profit margin (%)?

| product_category    |   orders |   revenue_inr_cr |   gross_profit_inr_lakhs |   avg_margin_pct |
|:--------------------|---------:|-----------------:|-------------------------:|-----------------:|
| Engineering Goods   |      278 |            98.11 |                  2679.56 |            27.87 |
| Textiles & Apparel  |      243 |            35.14 |                  1079.33 |            30.54 |
| Pharmaceuticals     |      241 |            21.28 |                   616.23 |            30.93 |
| Agri & Spices       |      248 |            11.17 |                   355.84 |            32.05 |
| Specialty Chemicals |      240 |             6.71 |                   216.36 |            30.92 |

Q2: How much net FX gain/loss (INR) occurred across settlement currencies, and which currency caused the largest loss?

| settlement_currency   |   orders |   net_fx_inr_lakhs |   avg_fx_per_order_inr |
|:----------------------|---------:|-------------------:|-----------------------:|
| EUR                   |      289 |             -13.08 |               -4524.31 |
| SAR                   |      100 |              -5.66 |               -5663.5  |
| SGD                   |      116 |              -5.2  |               -4478.97 |
| CAD                   |      105 |              -1.59 |               -1511.44 |
| USD                   |      119 |               0.08 |                  70.42 |
| JPY                   |      109 |               0.69 |                 636.82 |
| GBP                   |      103 |               1.25 |                1211.76 |
| AED                   |       99 |               3.36 |                3398.12 |
| ZAR                   |      110 |               3.44 |                3128.72 |
| AUD                   |      100 |               4.39 |                4389.08 |

Q3: What are the late-delivery and compliance exception rates across Indian origin ports?

| origin_port             |   total_orders |   late_or_hold_pct |   compliance_exception_pct |   avg_transit_days |
|:------------------------|---------------:|-------------------:|---------------------------:|-------------------:|
| Ennore Port (INENR)     |            442 |              66.74 |                      15.16 |              22.3  |
| Kattupalli Port (INKAT) |            413 |              67.8  |                      17.43 |              22.82 |
| Chennai Port (INMAA)    |            395 |              65.57 |                      14.94 |              22.38 |

Q4: Which top 5 destination countries and client tiers drive the highest gross profit (INR)?

| destination_country   | client_tier         |   orders |   gross_profit_inr_lakhs |   avg_margin_pct |
|:----------------------|:--------------------|---------:|-------------------------:|-----------------:|
| South Africa          | Tier 2 - Enterprise |       86 |                   363.94 |            30.97 |
| Singapore             | Tier 1 - Strategic  |       83 |                   336.19 |            30.13 |
| Netherlands           | Tier 4 - Growth     |       62 |                   300.18 |            31.35 |
| United States         | Tier 2 - Enterprise |       56 |                   260.36 |            30.22 |
| Japan                 | Tier 4 - Growth     |       41 |                   257.38 |            29.74 |

Q5: How do Sea Freight and Air Cargo compare on transit days, shipping cost %, and profit margin %?

| shipping_mode   |   orders |   avg_transit_days |   avg_shipping_cost_pct |   avg_margin_pct |   gross_profit_inr_lakhs |
|:----------------|---------:|-------------------:|------------------------:|-----------------:|-------------------------:|
| Sea Freight     |     1031 |              25.8  |                    5.06 |            30.94 |                  4429.67 |
| Air Cargo       |      219 |               7.02 |                   11.21 |            27.83 |                   517.64 |

5. Generated Visual Artifacts
- `results/charts/01_revenue_profit_by_category.png`
- `results/charts/02_fx_gain_loss_by_currency.png`
- `results/charts/03_delivery_compliance_by_port.png`
- `results/charts/04_client_tier_region_heatmap.png`
