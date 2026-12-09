-- Chart 4 (Metric / Big Number): Executive C-Suite Export KPIs
SELECT
    COUNT(order_id) AS total_orders,
    ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr,
    ROUND(CAST(SUM(gross_profit_inr) / 10000000.0 AS NUMERIC), 2) AS gross_profit_inr_cr,
    ROUND(CAST(AVG(profit_margin_pct) AS NUMERIC), 2) AS avg_margin_pct,
    ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_impact_inr_lakhs,
    ROUND(
        CAST(
            AVG(CASE WHEN actual_delivery_date IS NOT NULL THEN
                (CASE WHEN shipment_status = 'Delivered On-Time' THEN 100.0 ELSE 0.0 END)
            END) AS NUMERIC
        ),
        2
    ) AS on_time_delivery_pct
FROM fct_export_orders;
