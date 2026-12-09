-- Chart 3 (Pie): Realized Revenue Share by Settlement Currency
SELECT
    settlement_currency,
    COUNT(order_id) AS orders,
    ROUND(CAST(SUM(order_value_inr_realized) / 10000000.0 AS NUMERIC), 2) AS realized_revenue_inr_cr,
    ROUND(CAST(SUM(fx_gain_loss_inr) / 100000.0 AS NUMERIC), 2) AS net_fx_gain_loss_lakhs
FROM fct_export_orders
GROUP BY settlement_currency
ORDER BY realized_revenue_inr_cr DESC;
