# W6D5: Week 6 Project — NL SQL Dashboard on CRM Data Verification Report

*Generated At: 2026-12-10 21:04:30 | Database: `data/indian_crm.db` (`1,500` deals, `200` accounts, `15` reps, `3,000` activities)*

## 1. 5 CRM Training Q&A Pairs Loaded into Vanna
1. **Show headline CRM KPIs: total deals, open pipeline in Cr, closed-won revenue in Cr, win rate %, and avg sales cycle days.**
   ```sql
   SELECT * FROM vw_crm_pipeline_kpis;
   ```
2. **Show deal count and total value in INR crores by pipeline stage.**
   ```sql
   SELECT stage, COUNT(*) AS deals, ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS deal_value_inr_cr, ROUND(CAST(SUM(deal_value_inr * win_probability_pct / 100.0) / 10000000.0 AS NUMERIC), 2) AS weighted_value_inr_cr FROM crm_deals GROUP BY stage ORDER BY deal_value_inr_cr DESC;
   ```
3. **Compare lead sources by total deals, closed-won revenue in Cr, and win rate percentage.**
   ```sql
   SELECT lead_source, COUNT(*) AS total_deals, ROUND(CAST(SUM(CASE WHEN stage = 'Closed Won' THEN deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr, ROUND(CAST(SUM(CASE WHEN stage = 'Closed Won' THEN 100.0 ELSE 0.0 END) / NULLIF(SUM(CASE WHEN stage IN ('Closed Won', 'Closed Lost') THEN 1.0 ELSE 0.0 END), 0) AS NUMERIC), 2) AS win_rate_pct FROM crm_deals GROUP BY lead_source ORDER BY won_revenue_inr_cr DESC;
   ```
4. **Which top 5 sales reps achieved the highest quota attainment percentage?**
   ```sql
   SELECT r.rep_name, r.segment_pod, r.region, ROUND(CAST(r.annual_quota_inr / 10000000.0 AS NUMERIC), 2) AS quota_inr_cr, ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS won_inr_cr, ROUND(CAST(SUM(CASE WHEN d.stage = 'Closed Won' THEN d.deal_value_inr ELSE 0 END) * 100.0 / r.annual_quota_inr AS NUMERIC), 2) AS quota_attainment_pct FROM crm_reps AS r LEFT JOIN crm_deals AS d ON r.rep_id = d.rep_id GROUP BY r.rep_id, r.rep_name, r.segment_pod, r.region, r.annual_quota_inr ORDER BY quota_attainment_pct DESC LIMIT 5;
   ```
5. **Show monthly closed-won deal count and revenue in INR crores ordered chronologically.**
   ```sql
   SELECT SUBSTR(closed_date, 1, 7) AS closed_month, COUNT(*) AS won_deals, ROUND(CAST(SUM(deal_value_inr) / 10000000.0 AS NUMERIC), 2) AS won_revenue_inr_cr FROM crm_deals WHERE stage = 'Closed Won' AND closed_date IS NOT NULL GROUP BY closed_month ORDER BY closed_month ASC;
   ```

## 2. 10 CRM NL Queries Verified (`10/10` PASS)

| Query ID   | Natural Language CRM Query                                                                     | Chart Type   |   Rows | Manual SQL Match   |
|:-----------|:-----------------------------------------------------------------------------------------------|:-------------|-------:|:-------------------|
| NL-01      | Compare industry won revenue in Cr and win rate % ordered descending.                          | funnel_bar   |      7 | PASS               |
| NL-02      | Show deal count, average deal size in Lakhs, and average sales cycle days by customer segment. | funnel_bar   |      3 | PASS               |
| NL-03      | Show closed lost deal count and lost revenue in Cr by loss reason.                             | pie          |      4 | PASS               |
| NL-04      | Show open pipeline and weighted pipeline in Cr by region.                                      | funnel_bar   |      4 | PASS               |
| NL-05      | Identify the top 5 cities by closed-won revenue in INR crores.                                 | funnel_bar   |      5 | PASS               |
| NL-06      | List the top 5 largest open deals currently in Negotiation stage.                              | table        |      5 | PASS               |
| NL-07      | Summarize CRM activity count, completion rate %, and average duration by activity type.        | funnel_bar   |      5 | PASS               |
| NL-08      | List the top 5 accounts by closed-won revenue in INR lakhs.                                    | table        |      5 | PASS               |
| NL-09      | Show quarterly closed-won deal count and revenue in Cr ordered chronologically.                | line         |      6 | PASS               |
| NL-10      | Which top 5 sales reps logged the most completed activities?                                   | funnel_bar   |      5 | PASS               |

## 3. CIA Endpoint & Interactive Dashboard Check
- `GET /health` HTTP `200`: `{'status': 'ok', 'service': 'cia-crm-nl-sql-dashboard', 'database': 'indian_crm.db', 'trained_qa_pairs': 5, 'total_training_items': 14}`
- `GET /dashboard` HTTP `200` (`text/html` interactive CRM NL-to-SQL dashboard)
- `POST /cia/sql-analyst` HTTP `200` | Chart: `funnel_bar` | Rows: `7` | Takeaway: `Returned 7 row(s) (`funnel_bar`); top item: industry='SaaS' (win_rate_pct=59.06).`
- Dashboard PNG Exported: `results/crm_nl_sql_dashboard.png`
