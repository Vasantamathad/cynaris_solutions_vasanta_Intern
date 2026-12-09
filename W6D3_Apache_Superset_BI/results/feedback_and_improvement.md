# W6D3: Colleague Dashboard Review, Feedback & v2 Improvements

## 1. Presentation Session
- **Presenter:** Vasanta (Data Analyst Intern)
- **Reviewer:** Peer Data Analyst Intern (Cynaris TradeSight Analytics Cohort)
- **Reviewed Artifact:** `results/tradesight_bi_dashboard_v1.png` (5-chart BI dashboard: Metric Card, Category Bar, Monthly Line, Currency Pie, Origin Port SLA Table)

## 2. Feedback Received
1. **Metric Card Context Too Narrow (High Priority):** Displaying only Total Realized Revenue hid profitability (`Gross Profit` & `Margin %`), FX erosion (`Net FX Gain/Loss`), and delivery SLA performance from executive viewers.
2. **Pie Chart Slice Crowding:** Rendering all `10` settlement currencies individually created small `~5%`–`6%` slices with tight labels. Grouping currencies outside the Top 5 into an `"Other"` slice improves scan speed.
3. **Table Exception Visibility:** High compliance-exception routes in the Origin Port x Shipping Mode table needed visual conditional highlighting so bottlenecks stand out immediately.

## 3. Improvements Implemented in Dashboard v2 (`results/tradesight_bi_dashboard_v2_improved.png`)
- **Expanded Metric Banner:** Upgraded the single KPI tile to a 4-KPI executive banner showing **Total Realized Revenue**, **Gross Profit & Avg Margin %**, **Net FX Gain / Loss**, and **On-Time Delivery SLA %**.
- **Pie Chart Grouping:** Consolidated smaller currencies outside the Top 5 into `Other (5)` for clean, readable percentage callouts.
- **Bar, Line & Table Clarity:** Added direct INR Cr + Margin % data labels to bars, overlaid **Gross Profit** onto the monthly revenue line chart, and applied conditional red row highlighting (`>= 16%` compliance exception rate) on the Port SLA table.
