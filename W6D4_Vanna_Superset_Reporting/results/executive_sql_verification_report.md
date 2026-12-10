# W6D4: Combining Vanna + Superset for Executive Reporting — Verification Report

*Generated At: 2026-12-10 20:45:10 | Database: `data/tradesight_exec.db` (`1,250` orders)*

## 1. 5 Executive Q&A Pairs Trained in Vanna
1. **Show the headline C-suite KPI summary of total orders, realized revenue in Cr, gross profit in Cr, margin %, and net FX impact in Lakhs.**
   ```sql
   SELECT * FROM vw_c_suite_kpis;
   ```
2. **Which product categories generate the highest realized revenue and gross profit in INR crores?**
   ```sql
   SELECT product_category, orders, realized_revenue_inr_cr, gross_profit_inr_cr, avg_margin_pct FROM vw_category_executive ORDER BY realized_revenue_inr_cr DESC;
   ```
3. **Show monthly realized revenue and gross profit in INR crores ordered chronologically.**
   ```sql
   SELECT SUBSTR(CAST(order_date AS TEXT), 1, 7) AS order_month, COUNT(order_id) AS orders, ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr FROM fct_export_orders GROUP BY order_month ORDER BY order_month ASC;
   ```
4. **Compare settlement currency realized revenue in Cr and net FX gain or loss in Lakhs.**
   ```sql
   SELECT settlement_currency, COUNT(*) AS orders, ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr, ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_inr_lakhs FROM fct_export_orders GROUP BY settlement_currency ORDER BY realized_revenue_inr_cr DESC;
   ```
5. **Summarize compliance exception rate % and average transit days by Indian origin port.**
   ```sql
   SELECT origin_port, COUNT(*) AS orders, ROUND(CAST(AVG(transit_days) AS NUMERIC), 2) AS avg_transit_days, ROUND(CAST(AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END) AS NUMERIC), 2) AS compliance_exception_pct FROM fct_export_orders GROUP BY origin_port ORDER BY compliance_exception_pct DESC;
   ```

## 2. 10 Executive NL Queries Verified (`10/10` PASS)

| Query ID   | Natural Language Query                                                                            | Superset Chart   |   Rows | Manual SQL Match   |
|:-----------|:--------------------------------------------------------------------------------------------------|:-----------------|-------:|:-------------------|
| NL-01      | Show realized revenue, gross profit in Cr, and avg margin % by client tier.                       | table            |      4 | PASS               |
| NL-02      | Break down realized revenue in Cr and avg margin % by customer region.                            | bar              |      5 | PASS               |
| NL-03      | Show the top 5 destination countries by gross profit in Cr and profit share (%).                  | pie              |      5 | PASS               |
| NL-04      | Summarize quarterly realized revenue and gross profit trends in Cr ordered chronologically.       | line             |      5 | PASS               |
| NL-05      | Compare FX exposure tiers by order count and net FX gain/loss in Lakhs.                           | bar              |      3 | PASS               |
| NL-06      | Calculate estimated RoDTEP export incentive benefits in Lakhs by product category.                | bar              |      5 | PASS               |
| NL-07      | Compare origin port and shipping mode on revenue in Cr, transit days, and compliance exception %. | table            |      6 | PASS               |
| NL-08      | Identify the top 5 key account customers by realized revenue in Cr and gross profit in Lakhs.     | table            |      5 | PASS               |
| NL-09      | Evaluate customs handling cost in Lakhs and average delay days by compliance risk level.          | table            |      3 | PASS               |
| NL-10      | Summarize order distribution, realized revenue in Cr, and average margin % across margin tiers.   | bar              |      3 | PASS               |

## 3. CIA Endpoints & Superset Briefing Verification
- `GET /health` HTTP `200`: `{'status': 'ok', 'service': 'cia-vanna-superset-exec', 'database': 'tradesight_exec.db', 'trained_qa_pairs': 5, 'total_training_items': 14}`
- `POST /cia/sql-analyst` HTTP `200` | Chart: `table` | Rows: `4` | Takeaway: `Returned 4 row(s) (Superset `table`); top record: client_tier='Tier 2 - Enterprise' (avg_margin_pct=30.47).`
- `POST /cia/executive-briefing` HTTP `200` -> Rendered `results/vanna_superset_executive_briefing.png`
