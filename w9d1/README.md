# W9D1 - MLflow Tracking: Log DA Experiments

Experiment tracking pipeline using MLflow on the Indian B2B export dataset (`da_b2b_orders.csv`) to compare four regression models predicting order `gross_profit_inr`.

## Why MLflow Tracking Matters for DA Work

When iterating across data features, hyperparameters, and algorithms in notebooks or scripts, parameters and metrics quickly become hard to reproduce. MLflow records every run's parameters, metrics, tags, feature-importance artifacts, and trained scikit-learn pipelines in one searchable tracking store.

## Experiment Design

- Dataset: `da_b2b_orders.csv` (1,250 Indian export orders)
- Target: `gross_profit_inr`
- Engineered feature: `fx_drift_pct` (`(settlement_fx_rate - booking_fx_rate) / booking_fx_rate * 100`)
- Candidate models compared in experiment `CIA_DA_Export_Profit_Experiments`:
  1. `linear_regression_baseline`
  2. `ridge_alpha_10`
  3. `random_forest_depth_8` (`n_estimators=120`, `max_depth=8`)
  4. `gradient_boosting_lr_008` (`n_estimators=150`, `learning_rate=0.08`, `max_depth=4`)
- Logged per run:
  - Params: `model_name`, `test_size`, `random_state`, `train_rows`, `test_rows`, `feature_count`, model hyperparameters
  - Metrics: `rmse_inr`, `mae_inr`, `r2_score`, `train_time_sec`
  - Tags: `dataset`, `target`, `model_family`, `stage`
  - Artifacts: `analysis/top_features.csv`, `analysis/sample_predictions.csv`, and serialized sklearn pipeline (`model/`)

## Setup and Run

```powershell
python -m venv w9d1\.venv
w9d1\.venv\Scripts\Activate.ps1
pip install -r w9d1/requirements.txt

# Run automated pytest verification
pytest w9d1/test_mlflow.py -v

# Execute all 4 DA experiments and generate w9d1/mlflow_summary.json
python w9d1/train_experiments.py

# Launch MLflow UI to inspect runs visually
mlflow ui --backend-store-uri sqlite:///E:/Cynaris_solutions/w9d1/mlflow.db --port 5000
```

## Process Notes

1. Preprocessed numeric features (`StandardScaler`) and categorical columns (`OneHotEncoder` with `handle_unknown="ignore"`) inside a scikit-learn `ColumnTransformer` so training and inference transforms never drift.
2. Logged all four runs to a local SQLite MLflow tracking database (`w9d1/mlflow.db` with artifacts in `w9d1/mlruns`, both excluded from Git via `w9d1/.gitignore`) and exported a clean comparison JSON (`w9d1/mlflow_summary.json`) for PR review.
3. Selected the best model automatically by lowest validation `rmse_inr`.
