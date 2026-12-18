# W7D5: CIA Data Analyst Mode - 5-Query Full Feature Verification

- Dataset: `da_b2b_orders.csv` (1250 rows)
- Session Temp File: `c4e2ee33_da_b2b_orders.csv`
- Queries Succeeded: 5/5

| # | Question | Status | Chart.js Type | Chart Points | Latency (ms) |
|---|---|---|---|---:|---:|
| Q1 | Which are the top 5 destination countries by total gross_profit_inr? | success | bar | 5 | 5554.48 |
| Q2 | What is the total fx_gain_loss_inr by origin_port? | success | bar | 3 | 1169.36 |
| Q3 | How many orders are in each shipment_status category? | success | bar | 4 | 2112.08 |
| Q4 | What is the average shipping_cost_inr by shipping_mode? | success | bar | 2 | 1287.01 |
| Q5 | Show monthly total order_value_inr_realized trend. | success | line | 14 | 2531.12 |
