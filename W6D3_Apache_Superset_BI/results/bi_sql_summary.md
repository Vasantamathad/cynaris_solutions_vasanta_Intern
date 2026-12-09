# W6D3: Apache Superset BI Dashboard — SQL Query Results Summary

*Generated At: 2026-12-09 15:29:52 | Source: `data/tradesight.db` (`1,250` orders)*

## Dashboard Charts Exported
- **v1 Dashboard PNG:** `results/tradesight_bi_dashboard_v1.png`
- **v2 Improved Dashboard PNG:** `results/tradesight_bi_dashboard_v2_improved.png`

### `01_bar_category_revenue`

| product_category    |   orders |   realized_revenue_inr_cr |   gross_profit_inr_cr |   avg_margin_pct |
|:--------------------|---------:|--------------------------:|----------------------:|-----------------:|
| Engineering Goods   |      278 |                     98.11 |                 26.8  |            27.87 |
| Textiles & Apparel  |      243 |                     35.14 |                 10.79 |            30.54 |
| Pharmaceuticals     |      241 |                     21.28 |                  6.16 |            30.93 |
| Agri & Spices       |      248 |                     11.17 |                  3.56 |            32.05 |
| Specialty Chemicals |      240 |                      6.71 |                  2.16 |            30.92 |

### `02_line_monthly_revenue`

| order_month   |   orders |   realized_revenue_inr_cr |   gross_profit_inr_cr |
|:--------------|---------:|--------------------------:|----------------------:|
| 2025-01       |       80 |                      9.64 |                  2.7  |
| 2025-02       |       76 |                     11.33 |                  3.34 |
| 2025-03       |       96 |                     10.14 |                  2.98 |
| 2025-04       |       97 |                     14.85 |                  4.48 |
| 2025-05       |       79 |                     10.33 |                  2.99 |
| 2025-06       |       90 |                     12.22 |                  3.59 |
| 2025-07       |      101 |                     11.19 |                  3.21 |
| 2025-08       |       82 |                     10.25 |                  2.86 |
| 2025-09       |      100 |                     15.84 |                  4.39 |
| 2025-10       |       90 |                     10.49 |                  2.94 |
| 2025-11       |       92 |                     12.93 |                  3.82 |
| 2025-12       |       92 |                     18.44 |                  5.07 |
| 2026-01       |       84 |                     12.57 |                  3.59 |
| 2026-02       |       91 |                     12.19 |                  3.51 |

### `03_pie_currency_share`

| settlement_currency   |   orders |   realized_revenue_inr_cr |   net_fx_gain_loss_lakhs |
|:----------------------|---------:|--------------------------:|-------------------------:|
| EUR                   |      289 |                     40.49 |                   -13.08 |
| JPY                   |      109 |                     18.92 |                     0.69 |
| SGD                   |      116 |                     16.98 |                    -5.2  |
| USD                   |      119 |                     16.68 |                     0.08 |
| AUD                   |      100 |                     16.23 |                     4.39 |
| GBP                   |      103 |                     16.01 |                     1.25 |
| ZAR                   |      110 |                     15.85 |                     3.44 |
| SAR                   |      100 |                     11.66 |                    -5.66 |
| AED                   |       99 |                     11.12 |                     3.36 |
| CAD                   |      105 |                      8.46 |                    -1.59 |

### `04_metric_kpis`

|   total_orders |   realized_revenue_inr_cr |   gross_profit_inr_cr |   avg_margin_pct |   net_fx_impact_inr_lakhs |   on_time_delivery_pct |
|---------------:|--------------------------:|----------------------:|-----------------:|--------------------------:|-----------------------:|
|           1250 |                    172.41 |                 49.47 |            30.39 |                     -12.3 |                  35.14 |

### `05_table_port_sla_summary`

| origin_port             | shipping_mode   |   orders |   revenue_inr_cr |   avg_transit_days |   on_time_pct |   compliance_exception_pct |
|:------------------------|:----------------|---------:|-----------------:|-------------------:|--------------:|---------------------------:|
| Chennai Port (INMAA)    | Sea Freight     |      334 |            43.42 |              25.22 |         38.54 |                      15.87 |
| Chennai Port (INMAA)    | Air Cargo       |       61 |             6.17 |               6.74 |         26.32 |                       9.84 |
| Ennore Port (INENR)     | Sea Freight     |      360 |            52.93 |              25.93 |         33.82 |                      16.94 |
| Ennore Port (INENR)     | Air Cargo       |       82 |             6.86 |               6.9  |         40    |                       7.32 |
| Kattupalli Port (INKAT) | Sea Freight     |      337 |            56.31 |              26.22 |         33.23 |                      17.51 |
| Kattupalli Port (INKAT) | Air Cargo       |       76 |             6.72 |               7.39 |         36.62 |                      17.11 |
