W9D4 - MLflow Dashboard: Compare Model Versions

Model version registration, side-by-side metric comparison, alias assignment, and dashboard visualization using MLflow on the da_b2b_orders.csv dataset.

Why Comparing Model Versions in a Dashboard Matters

Teams rarely keep only one model in production. Comparing candidate versions side-by-side on validation RMSE, MAE, R2, and error delta makes promotion decisions transparent and reproducible before moving the champion alias.

Process Implemented in compare_versions.py

1. Registers 4 candidate versions under export_profit_comparison_model in a SQLite MLflow backend (w9d4/mlflow.db):
   - Version 1: LinearRegression
   - Version 2: Ridge (alpha=10.0)
   - Version 3: RandomForestRegressor (n_estimators=120, max_depth=8)
   - Version 4: GradientBoostingRegressor (n_estimators=150, learning_rate=0.08)
2. Queries all ModelVersion records and their linked MLflow runs via MlflowClient.
3. Ranks every version by lowest RMSE, calculates RMSE delta vs the best model, and assigns champion and challenger aliases.
4. Exports w9d4/version_comparison.json and builds w9d4/comparison_dashboard.html (comparison matrix plus Chart.js RMSE and R2 charts).

Setup and Run

python -m venv w9d4\.venv
w9d4\.venv\Scripts\Activate.ps1
pip install -r w9d4/requirements.txt

Run automated tests:
pytest w9d4/test_compare.py -v

Register 4 versions, compare metrics, and generate dashboard files:
python w9d4/compare_versions.py

Launch MLflow Dashboard to compare runs and registered versions in browser:
mlflow ui --backend-store-uri sqlite:///E:/Cynaris_solutions/w9d4/mlflow.db --port 5000

You can also open w9d4/comparison_dashboard.html directly in your browser.
