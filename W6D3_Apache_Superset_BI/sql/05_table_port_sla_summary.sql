-- Chart 5 (Table): Origin Port x Shipping Mode Operational SLA & Compliance Table
SELECT
    origin_port,
    shipping_mode,
    COUNT(order_id) AS orders,
    ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS revenue_inr_cr,
    ROUND(CAST(AVG(transit_days) AS NUMERIC), 2) AS avg_transit_days,
    ROUND(
        CAST(
            AVG(CASE WHEN actual_delivery_date IS NOT NULL THEN
                (CASE WHEN shipment_status = 'Delivered On-Time' THEN 100.0 ELSE 0.0 END)
            END) AS NUMERIC
        ),
        2
    ) AS on_time_pct,
    ROUND(
        CAST(
            AVG(CASE WHEN compliance_status = 'Exception Flagged' THEN 100.0 ELSE 0.0 END) AS NUMERIC
        ),
        2
    ) AS compliance_exception_pct
FROM fct_export_orders
GROUP BY origin_port, shipping_mode
ORDER BY origin_port ASC, orders DESC;
