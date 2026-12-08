W6D2: Vanna Custom Domain SQL Patterns — Verification Report

Generated At: 2026-12-08 11:59:41 | Database: `data/tradesight.db` (`1,250` orders)

1.5 Custom SQL Pattern Q&A Pairs Trained
1.Estimate total RoDTEP export incentive benefit in INR by product category using a CTE.
   sql
   WITH incentive_orders AS (SELECT p.category, o.order_value_inr_realized, (o.order_value_inr_realized * p.export_incentive_rate) AS est_incentive_inr FROM fct_export_orders AS o JOIN dim_products AS p ON o.product_id = p.product_id) SELECT category, COUNT(*) AS orders, ROUND(SUM(order_value_inr_realized), 2) AS realized_revenue_inr, ROUND(SUM(est_incentive_inr), 2) AS est_export_incentive_inr FROM incentive_orders GROUP BY category ORDER BY est_export_incentive_inr DESC;
   
2.Rank products within each category by gross profit in INR using window functions.
   sql
   WITH product_profit AS (SELECT p.category, p.product_name, ROUND(SUM(o.gross_profit_inr), 2) AS total_gross_profit_inr FROM fct_export_orders AS o JOIN dim_products AS p ON o.product_id = p.product_id GROUP BY p.category, p.product_name) SELECT category, product_name, total_gross_profit_inr, RANK() OVER (PARTITION BY category ORDER BY total_gross_profit_inr DESC) AS category_profit_rank FROM product_profit ORDER BY category ASC, category_profit_rank ASC;
   
3.Calculate cumulative monthly realized revenue in INR across time using a running window sum.
   sql
   WITH monthly_rev AS (SELECT SUBSTR(order_date, 1, 7) AS order_month, ROUND(SUM(order_value_inr_realized), 2) AS monthly_revenue_inr FROM fct_export_orders GROUP BY order_month) SELECT order_month, monthly_revenue_inr, ROUND(SUM(monthly_revenue_inr) OVER (ORDER BY order_month), 2) AS cumulative_revenue_inr FROM monthly_rev ORDER BY order_month ASC;
   
4.Break down order count and net FX gain or loss in INR by FX exposure tier.
   sql
   SELECT fx_exposure_tier, COUNT(*) AS orders, ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr, ROUND(AVG(ABS(fx_drift_pct)), 3) AS avg_abs_drift_pct FROM fct_export_orders GROUP BY fx_exposure_tier ORDER BY orders DESC;

5.Show compliance exception rate and average compliance delay days by customer region.
   sql
   SELECT c.region, COUNT(o.order_id) AS orders, ROUND(AVG(CASE WHEN o.compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END), 2) AS exception_rate_pct, ROUND(AVG(o.compliance_delay_days), 2) AS avg_compliance_delay_days FROM fct_export_orders AS o JOIN dim_customers AS c ON o.customer_id = c.customer_id GROUP BY c.region ORDER BY exception_rate_pct DESC;

2. 10 Domain Natural Language Queries (`10/10` Verified)

| Query ID   | Natural Language Question                                                                                                                 | SQL Patterns Used                                                            |   Rows | Manual SQL Match   |
|:-----------|:------------------------------------------------------------------------------------------------------------------------------------------|:-----------------------------------------------------------------------------|-------:|:-------------------|
| NL-01      | Rank customers by realized revenue within each client tier and show the top 2 per tier.                                                   | CTE (WITH), Window Function (OVER), Star Schema JOIN, Aggregation (GROUP BY) |      8 | PASS               |
| NL-02      | Calculate each destination country's share (%) of total gross profit in INR ordered descending.                                           | CTE (WITH), Window Function (OVER), Aggregation (GROUP BY)                   |     12 | PASS               |
| NL-03      | Compare realized revenue and estimated export incentive benefit in INR for products requiring a special license versus those that do not. | CASE Expression, Star Schema JOIN, Aggregation (GROUP BY)                    |      2 | PASS               |
| NL-04      | Summarize order count, realized revenue, and average shipping cost in INR across margin tiers.                                            | Aggregation (GROUP BY)                                                       |      3 | PASS               |
| NL-05      | Show monthly realized revenue in INR with a 3-month moving average ordered chronologically.                                               | CTE (WITH), Window Function (OVER), Aggregation (GROUP BY)                   |     14 | PASS               |
| NL-06      | What is the total customs handling cost and average compliance delay days across compliance risk levels?                                  | Aggregation (GROUP BY)                                                       |      3 | PASS               |
| NL-07      | Show order count, on-time delivery rate percentage, and average transit days for each origin port and shipping mode.                      | CASE Expression, Aggregation (GROUP BY)                                      |      6 | PASS               |
| NL-08      | Compare total booked revenue, realized revenue, and customer count across payment terms.                                                  | Star Schema JOIN, Aggregation (GROUP BY)                                     |      6 | PASS               |
| NL-09      | Find the top 5 orders with the largest negative FX loss where FX exposure tier is High Volatility.                                        | CTE (WITH)                                                                   |      5 | PASS               |
| NL-10      | Show yearly realized revenue in INR by product category ordered by year and revenue.                                                      | CTE (WITH), Star Schema JOIN, Aggregation (GROUP BY)                         |     10 | PASS               |

3.CIA Endpoint End-to-End Check (`POST /cia/sql-analyst`)
- `GET /health` HTTP Status: `200` (`{'status': 'ok', 'service': 'cia-sql-analyst-w6d2', 'database': 'tradesight.db', 'custom_patterns_enabled': True, 'trained_qa_pairs': 5, 'total_training_items': 14}`)
- `POST /cia/sql-analyst` HTTP Status: `200` | Patterns: `['CTE (WITH)', 'Window Function (OVER)', 'Star Schema JOIN', 'Aggregation (GROUP BY)']` | Rows: `8` | Summary: `Generated read-only SQL (CTE (WITH), Window Function (OVER), Star Schema JOIN, Aggregation (GROUP BY)) returning 8 row(s) in 31.43 ms.`
