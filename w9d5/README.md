W9D5 Week 9 Project Tracked DA Experiment Pipeline

End-to-end tracked Data Analyst experiment pipeline built with MLflow and scikit-learn on the da_b2b_orders.csv dataset.

Why a Tracked Experiment Pipeline Matters
In real analytics teams, data preprocessing, model training, registry promotion, A/B validation, and reporting are often disconnected scripts. Combining them into one tracked pipeline guarantees every version, metric, feature importance table, and A/B test result can be traced and reproduced.

Pipeline Stages in pipeline.py
1. Data Ingestion and Feature Engineering: Reads da_b2b_orders.csv (1,250 export orders), creates fx_drift_pct and cost_to_booked_ratio, and splits orders into train (60 percent), validation (20 percent), and A/B holdout (20 percent).
2. MLflow Experiment Tracking: Trains 3 candidate models (LinearRegression, Ridge with alpha 10.0, GradientBoostingRegressor with 150 trees) in experiment CIA_W9_Tracked_DA_Pipeline using SQLite tracking store w9d5/mlflow.db, logging params, metrics, and top_features.csv artifacts.
3. Model Registry and Alias Promotion: Registers every candidate version under export_profit_w9_pipeline and assigns champion and challenger aliases based on lowest validation RMSE.
4. Registry-Backed A/B Holdout Test: Loads champion and challenger directly from the MLflow Registry, evaluates both across a 50/50 holdout split, runs a Welch two-sample t-test, and logs nested parent/child A/B runs.
5. Reporting Outputs: Exports w9d5/pipeline_summary.json and w9d5/pipeline_dashboard.html.

Setup and Run
python -m venv w9d5\.venv
w9d5\.venv\Scripts\Activate.ps1
pip install -r w9d5/requirements.txt

Run automated end-to-end pytest check:
pytest w9d5/test_pipeline.py -v

Run full tracked pipeline and generate outputs:
python w9d5/pipeline.py

Launch MLflow UI to inspect runs, registry versions, and A/B tests:
mlflow ui --backend-store-uri sqlite:///E:/Cynaris_solutions/w9d5/mlflow.db --port 5000
