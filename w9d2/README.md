# W9D2 - MLflow Model Registry for Analyst Models

Model registration, versioning, alias promotion, and alias-based model loading using MLflow Model Registry on the `da_b2b_orders.csv` dataset.

## Why Model Registry Exists

Experiment tracking records many training runs, while the Model Registry organizes approved candidate models under one stable model name (`export_profit_analyst_model`). Analysts and downstream apps load `models:/export_profit_analyst_model@champion` instead of hardcoding run IDs whenever a better model version is promoted.

## Workflow Implemented in `registry.py`

1. Trains two candidate pipelines predicting `gross_profit_inr`:
   - Version 1: `Ridge(alpha=10.0)`
   - Version 2: `GradientBoostingRegressor(n_estimators=150, learning_rate=0.08, max_depth=4)`
2. Registers both runs under `export_profit_analyst_model` in a SQLite MLflow backend (`w9d2/mlflow.db`).
3. Adds model and version descriptions plus dataset/metric tags via `MlflowClient`.
4. Compares validation `rmse_inr` and assigns `@champion` to the better version and `@challenger` to the runner-up.
5. Loads `models:/export_profit_analyst_model@champion`, runs sample predictions, and saves `w9d2/registry_summary.json`.

## Setup and Run

```powershell
python -m venv w9d2\.venv
w9d2\.venv\Scripts\Activate.ps1
pip install -r w9d2/requirements.txt

# Run automated registry tests
pytest w9d2/test_registry.py -v

# Register versions, assign @champion / @challenger, and generate w9d2/registry_summary.json
python w9d2/registry.py

# Inspect registered models and versions in MLflow UI
mlflow ui --backend-store-uri sqlite:///E:/Cynaris_solutions/w9d2/mlflow.db --port 5000
```
