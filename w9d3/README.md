# W9D3 - A/B Test Tracking with MLflow

Controlled A/B test tracking workflow using MLflow nested runs on `da_b2b_orders.csv` to compare a baseline model (Variant A) against a candidate model (Variant B) across a 50/50 evaluation split.

## Why A/B Test Tracking Matters

Offline training accuracy does not always tell teams whether a new variant creates a statistically meaningful gain on live split traffic. Tracking Variant A, Variant B, and the statistical significance test together in MLflow keeps traffic allocation, business KPIs, p-values, and rollout decisions auditable in one place.

## Workflow Implemented in `ab_test_tracking.py`

1. Splits `da_b2b_orders.csv` into a training set (60%) and an A/B evaluation split (40%, divided 50/50 into Variant A and Variant B).
2. Fits Variant A control (`Ridge`) and Variant B treatment (`GradientBoostingRegressor`) predicting `gross_profit_inr`.
3. Logs a parent summary run (`ab_test_ab_export_profit_v1`) containing:
   - Welch two-sample t-test (`welch_t_stat`, `p_value`, `is_significant` at `alpha=0.05`)
   - MAE reduction and `within_10pct_uplift_pct`
   - Final decision tag (`decision`) and `ab_analysis/ab_test_results.csv` artifact
4. Logs two nested child runs (`variant_A_control` and `variant_B_treatment`) with per-variant `mae_inr`, `rmse_inr`, `r2_score`, `within_10pct_rate`, traffic split, and sample size.
5. Writes `w9d3/ab_test_summary.json`.

## Setup and Run

```powershell
python -m venv w9d3\.venv
w9d3\.venv\Scripts\Activate.ps1
pip install -r w9d3/requirements.txt

# Run automated pytest verification
pytest w9d3/test_ab_tracking.py -v

# Execute the A/B test and generate w9d3/ab_test_summary.json
python w9d3/ab_test_tracking.py

# Inspect parent/nested A/B runs in MLflow UI
mlflow ui --backend-store-uri sqlite:///E:/Cynaris_solutions/w9d3/mlflow.db --port 5000
```
