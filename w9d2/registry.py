import inspect
import json
import math
from pathlib import Path

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from mlflow import MlflowClient
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET = BASE_DIR.parent / "da_b2b_orders.csv"
DEFAULT_DB = BASE_DIR / "mlflow.db"
DEFAULT_ARTIFACTS = BASE_DIR / "mlruns"
SUMMARY_FILE = BASE_DIR / "registry_summary.json"

EXPERIMENT_NAME = "CIA_DA_Model_Registry_Demo"
MODEL_NAME = "export_profit_analyst_model"

NUMERIC_FEATURES = [
    "order_quantity",
    "order_value_inr_booked",
    "cogs_inr",
    "shipping_cost_inr",
    "customs_handling_inr",
    "transit_days",
    "compliance_delay_days",
    "fx_drift_pct",
]

CATEGORICAL_FEATURES = [
    "shipping_mode",
    "origin_port",
    "settlement_currency",
    "compliance_status",
]

TARGET_COL = "gross_profit_inr"


def load_data(csv_path: Path = DEFAULT_DATASET):
    df = pd.read_csv(csv_path)
    df.columns = [str(c).strip() for c in df.columns]
    df["fx_drift_pct"] = (
        (df["settlement_fx_rate"] - df["booking_fx_rate"])
        / df["booking_fx_rate"].replace(0, np.nan)
    ).fillna(0.0) * 100.0

    cols = NUMERIC_FEATURES + CATEGORICAL_FEATURES + [TARGET_COL]
    clean = df[cols].dropna(subset=[TARGET_COL]).copy()
    return clean[NUMERIC_FEATURES + CATEGORICAL_FEATURES], clean[TARGET_COL].astype(float)


def build_pipeline(estimator):
    num_pipe = Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())])
    cat_pipe = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("encoder", OneHotEncoder(handle_unknown="ignore"))])
    prep = ColumnTransformer([("num", num_pipe, NUMERIC_FEATURES), ("cat", cat_pipe, CATEGORICAL_FEATURES)])
    return Pipeline([("prep", prep), ("model", estimator)])


def run_registry_workflow(
    csv_path: Path = DEFAULT_DATASET,
    db_path: Path = DEFAULT_DB,
    artifacts_dir: Path = DEFAULT_ARTIFACTS,
    summary_path: Path = SUMMARY_FILE,
):
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    tracking_uri = f"sqlite:///{db_path.resolve().as_posix()}"
    mlflow.set_tracking_uri(tracking_uri)

    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=artifacts_dir.resolve().as_uri())
    mlflow.set_experiment(EXPERIMENT_NAME)

    X, y = load_data(csv_path)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    candidates = [
        ("v1_ridge_alpha_10", Ridge(alpha=10.0, random_state=42), {"model": "Ridge", "alpha": 10.0}),
        ("v2_gbr_150_trees", GradientBoostingRegressor(n_estimators=150, learning_rate=0.08, max_depth=4, random_state=42), {"model": "GradientBoostingRegressor", "n_estimators": 150}),
    ]

    client = MlflowClient(tracking_uri=tracking_uri)
    versions_logged = []

    use_name_param = "name" in inspect.signature(mlflow.sklearn.log_model).parameters

    for run_name, estimator, params in candidates:
        pipe = build_pipeline(estimator)
        with mlflow.start_run(run_name=run_name) as run:
            pipe.fit(X_train, y_train)
            preds = pipe.predict(X_test)
            rmse = round(math.sqrt(mean_squared_error(y_test, preds)), 2)
            mae = round(float(mean_absolute_error(y_test, preds)), 2)
            r2 = round(float(r2_score(y_test, preds)), 4)

            mlflow.log_params(params)
            mlflow.log_metrics({"rmse_inr": rmse, "mae_inr": mae, "r2_score": r2})

            kwargs = {
                "serialization_format": mlflow.sklearn.SERIALIZATION_FORMAT_CLOUDPICKLE,
                "registered_model_name": MODEL_NAME,
            }
            if use_name_param:
                info = mlflow.sklearn.log_model(pipe, name="model", **kwargs)
            else:
                info = mlflow.sklearn.log_model(pipe, artifact_path="model", **kwargs)

            ver = getattr(info, "registered_model_version", None)
            if ver is None:
                matched = client.search_model_versions(f"name='{MODEL_NAME}'")
                ver = max(int(v.version) for v in matched)
            ver = str(ver)

            client.update_model_version(
                name=MODEL_NAME,
                version=ver,
                description=f"{run_name} trained on {len(X_train)} rows (RMSE={rmse}, R2={r2})",
            )
            client.set_model_version_tag(MODEL_NAME, ver, "dataset", csv_path.name)
            client.set_model_version_tag(MODEL_NAME, ver, "rmse_inr", str(rmse))

            versions_logged.append(
                {
                    "version": ver,
                    "run_id": run.info.run_id,
                    "run_name": run_name,
                    "rmse_inr": rmse,
                    "mae_inr": mae,
                    "r2_score": r2,
                    "model_uri": getattr(info, "model_uri", f"runs:/{run.info.run_id}/model"),
                }
            )

    client.update_registered_model(
        name=MODEL_NAME,
        description="Analyst regression model predicting gross_profit_inr for Indian export orders.",
    )

    ranked = sorted(versions_logged, key=lambda x: x["rmse_inr"])
    champion = ranked[0]
    challenger = ranked[1]

    client.set_registered_model_alias(MODEL_NAME, "champion", champion["version"])
    client.set_registered_model_alias(MODEL_NAME, "challenger", challenger["version"])
    client.set_model_version_tag(MODEL_NAME, champion["version"], "lifecycle", "champion")
    client.set_model_version_tag(MODEL_NAME, challenger["version"], "lifecycle", "challenger")

    champion_uri = f"models:/{MODEL_NAME}@champion"
    loaded = mlflow.sklearn.load_model(champion_uri)
    sample_preds = [round(float(v), 2) for v in loaded.predict(X_test.iloc[:5])]
    actuals = [round(float(v), 2) for v in y_test.iloc[:5].values]

    summary = {
        "tracking_uri": tracking_uri,
        "experiment_name": EXPERIMENT_NAME,
        "registered_model": MODEL_NAME,
        "champion_version": champion["version"],
        "challenger_version": challenger["version"],
        "champion_uri": champion_uri,
        "versions": versions_logged,
        "sample_inference": {
            "actual_gross_profit_inr": actuals,
            "predicted_gross_profit_inr": sample_preds,
        },
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    out = run_registry_workflow()
    print(f"Registered model: {out['registered_model']}")
    for v in out["versions"]:
        print(f"Version {v['version']} ({v['run_name']}): RMSE={v['rmse_inr']}, MAE={v['mae_inr']}, R2={v['r2_score']}")
    print(f"Promoted champion: version {out['champion_version']} ({out['champion_uri']})")
    print(f"Sample predictions: {out['sample_inference']['predicted_gross_profit_inr']}")
