-- Chart 1 (Bar): Realized Revenue (INR Cr) & Average Margin (%) by Product Category
SELECT
    p.category AS product_category,
    COUNT(o.order_id) AS orders,
    ROUND(CAST(SUM(o.order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr,
    ROUND(CAST(SUM(o.gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr,
    ROUND(CAST(AVG(o.profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct
FROM fct_export_orders AS o
JOIN dim_products AS p
    ON o.product_id = p.product_id
GROUP BY p.category
ORDER BY realized_revenue_inr_cr DESC;
