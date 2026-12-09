-- Chart 2 (Line): Monthly Realized Revenue & Gross Profit Trend (INR Crores)
SELECT
    SUBSTR(CAST(order_date AS TEXT), 1, 7) AS order_month,
    COUNT(order_id) AS orders,
    ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr,
    ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr
FROM fct_export_orders
GROUP BY SUBSTR(CAST(order_date AS TEXT), 1, 7)
ORDER BY order_month ASC;
