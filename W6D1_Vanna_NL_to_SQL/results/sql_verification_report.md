W6D1: Vanna NL-to-SQL & CIA Endpoint Verification Report

Generated At: 2026-12-06 20:09:04 | Database: `data/tradesight.db` (`1,250` orders)

1. 5 Training Q&A Pairs Loaded into Vanna
1.What is the total realized revenue and gross profit in INR across all export orders?
   sql
   SELECT COUNT(*) AS total_orders, ROUND(SUM(order_value_inr_realized), 2) AS total_revenue_inr, ROUND(SUM(gross_profit_inr), 2) AS total_gross_profit_inr FROM fct_export_orders;
   
2.Which product category generated the highest realized revenue in INR?
   sql
   SELECT p.category, COUNT(*) AS orders, ROUND(SUM(o.order_value_inr_realized), 2) AS total_revenue_inr FROM fct_export_orders AS o JOIN dim_products AS p ON o.product_id = p.product_id GROUP BY p.category ORDER BY total_revenue_inr DESC LIMIT 1;
   
3.Show total FX gain or loss in INR by settlement currency.
   sql
   SELECT settlement_currency, COUNT(*) AS orders, ROUND(SUM(fx_gain_loss_inr), 2) AS net_fx_gain_loss_inr FROM fct_export_orders GROUP BY settlement_currency ORDER BY net_fx_gain_loss_inr DESC;
   
4.What is the order count and average transit days by Indian origin port?
   sql
   SELECT origin_port, COUNT(*) AS orders, ROUND(AVG(transit_days), 2) AS avg_transit_days FROM fct_export_orders GROUP BY origin_port ORDER BY orders DESC;
   
5.Compare Sea Freight and Air Cargo on order count and average shipping cost in INR.
   sql
   SELECT shipping_mode, COUNT(*) AS orders, ROUND(AVG(shipping_cost_inr), 2) AS avg_shipping_cost_inr FROM fct_export_orders GROUP BY shipping_mode ORDER BY orders DESC;

2.10 Natural Language Query Verification (`10/10` Verified)

| Query ID   | Natural Language Question                                                                                   |   Rows | Generation Mode                           | Manual SQL Match   |
|:-----------|:------------------------------------------------------------------------------------------------------------|-------:|:------------------------------------------|:-------------------|
| NL-01      | List total realized revenue and order count for each product category ordered by revenue descending.        |      5 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-02      | Which top 5 destination countries delivered the highest gross profit in INR?                                |      5 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-03      | What is the compliance exception rate percentage by Indian origin port?                                     |      3 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-04      | Show net FX gain or loss in INR for each settlement currency from lowest to highest.                        |     10 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-05      | Which top 5 customers by company name generated the highest realized revenue in INR?                        |      5 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-06      | Compare Sea Freight and Air Cargo on average transit days and average profit margin percentage.             |      2 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-07      | How many orders and total gross profit came from each client tier?                                          |      4 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-08      | List the top 5 products by total units sold along with their category.                                      |      5 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-09      | What is the monthly order count and realized revenue in INR ordered chronologically?                        |     14 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |
| NL-10      | Which orders are Customs Hold / Delayed and what are their destination countries and compliance flag types? |     10 | Vanna RAG + Deterministic SQL Synthesizer | PASS               |

3. CIA Endpoint End-to-End Check (`POST /cia/sql-analyst`)
- `GET /health` HTTP Status: `200` (`{'status': 'ok', 'service': 'cia-sql-analyst', 'database': 'tradesight.db', 'trained_qa_pairs': 5, 'total_training_items': 12}`)
- `POST /cia/sql-analyst` HTTP Status: `200` | Rows: `5` | Summary: `Generated read-only SQL (Vanna RAG + Deterministic SQL Synthesizer) returning 5 row(s) in 6.54 ms.`
