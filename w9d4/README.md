W9D4 MLflow Dashboard Compare Model Versions

Model version registration, metric comparison, alias assignment, and dashboard visualization using MLflow on the da_b2b_orders.csv dataset.

Why Comparing Model Versions Matters
Teams rarely keep only one model in production. Comparing candidate versions side by side on validation RMSE, MAE, R2, and error delta makes promotion decisions transparent and clear before updating the champion alias.

Process Implemented in compare_versions.py
1. Registers 4 candidate versions under export_profit_comparison_model in a SQLite MLflow backend at w9d4/mlflow.db:
   Version 1: LinearRegression
   Version 2: Ridge with alpha 10.0
   Version 3: RandomForestRegressor with 120 trees and max depth 8
   Version 4: GradientBoostingRegressor with 150 trees and learning rate 0.08
2. Queries all registered versions and their linked MLflow runs through MlflowClient, reading validation RMSE, MAE, and R2 from each run.
3. Ranks versions by lowest RMSE (breaking ties by version number), calculates each RMSE delta against the best version, then assigns the champion and challenger aliases.
4. Exports `w9d4/version_comparison.json` and builds `w9d4/comparison_dashboard.html` with a comparison matrix, summary cards, and Chart.js RMSE and R2 charts. The matrix remains horizontally scrollable on narrow screens.

The comparison stops with a clear error if the model has no registered versions. Missing required metrics are treated as invalid run data rather than being silently scored as zero.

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
