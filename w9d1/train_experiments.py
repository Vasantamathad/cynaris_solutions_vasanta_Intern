import inspect
import json
import math
import os
import tempfile
import time
from pathlib import Path

os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET = BASE_DIR.parent / "da_b2b_orders.csv"
DEFAULT_MLRUNS = BASE_DIR / "mlruns"
SUMMARY_FILE = BASE_DIR / "mlflow_summary.json"
EXPERIMENT_NAME = "CIA_DA_Export_Profit_Experiments"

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


def load_and_prepare_data(csv_path: Path = DEFAULT_DATASET):
    df = pd.read_csv(csv_path)
    df.columns = [str(c).strip() for c in df.columns]

    # Compute pre-settlement FX drift percentage as an explicit analytical feature
    df["fx_drift_pct"] = (
        (df["settlement_fx_rate"] - df["booking_fx_rate"])
        / df["booking_fx_rate"].replace(0, np.nan)
    ).fillna(0.0) * 100.0

    required = NUMERIC_FEATURES + CATEGORICAL_FEATURES + [TARGET_COL]
    clean = df[required].dropna(subset=[TARGET_COL]).copy()

    X = clean[NUMERIC_FEATURES + CATEGORICAL_FEATURES]
    y = clean[TARGET_COL].astype(float)
    return X, y, len(df), len(clean)


def build_preprocessor():
    num_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    cat_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("encoder", OneHotEncoder(handle_unknown="ignore")),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", num_pipe, NUMERIC_FEATURES),
            ("cat", cat_pipe, CATEGORICAL_FEATURES),
        ]
    )


def get_candidate_models(random_state: int = 42):
    return [
        (
            "linear_regression_baseline",
            "linear",
            LinearRegression(),
            {"fit_intercept": True},
        ),
        (
            "ridge_alpha_10",
            "linear",
            Ridge(alpha=10.0, random_state=random_state),
            {"alpha": 10.0},
        ),
        (
            "random_forest_depth_8",
            "tree_ensemble",
            RandomForestRegressor(n_estimators=120, max_depth=8, random_state=random_state),
            {"n_estimators": 120, "max_depth": 8},
        ),
        (
            "gradient_boosting_lr_008",
            "boosting",
            GradientBoostingRegressor(
                n_estimators=150,
                learning_rate=0.08,
                max_depth=4,
                random_state=random_state,
            ),
            {"n_estimators": 150, "learning_rate": 0.08, "max_depth": 4},
        ),
    ]


def _extract_feature_importance(pipeline: Pipeline) -> pd.DataFrame:
    prep = pipeline.named_steps["prep"]
    model = pipeline.named_steps["model"]
    names = list(prep.get_feature_names_out())

    if hasattr(model, "feature_importances_"):
        scores = model.feature_importances_
    elif hasattr(model, "coef_"):
        scores = np.abs(np.ravel(model.coef_))
    else:
        scores = np.zeros(len(names))

    imp = pd.DataFrame({"feature": names, "importance": scores})
    return imp.sort_values("importance", ascending=False).head(15).reset_index(drop=True)


def run_experiments(
    csv_path: Path = DEFAULT_DATASET,
    mlruns_dir: Path = DEFAULT_MLRUNS,
    summary_path: Path = SUMMARY_FILE,
    tracking_uri: str | None = None,
    test_size: float = 0.2,
    random_state: int = 42,
):
    mlruns_dir.mkdir(parents=True, exist_ok=True)
    if tracking_uri is None:
        db_path = mlruns_dir.parent / "mlflow.db"
        tracking_uri = f"sqlite:///{db_path.resolve().as_posix()}"

    mlflow.set_tracking_uri(tracking_uri)
    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=mlruns_dir.resolve().as_uri())
    mlflow.set_experiment(EXPERIMENT_NAME)

    X, y, raw_rows, clean_rows = load_and_prepare_data(csv_path)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state
    )

    results = []
    for run_name, model_family, estimator, hyperparams in get_candidate_models(random_state):
        pipe = Pipeline(steps=[("prep", build_preprocessor()), ("model", estimator)])

        with mlflow.start_run(run_name=run_name) as run:
            t0 = time.perf_counter()
            pipe.fit(X_train, y_train)
            train_sec = round(time.perf_counter() - t0, 4)

            preds = pipe.predict(X_test)
            rmse = round(math.sqrt(mean_squared_error(y_test, preds)), 2)
            mae = round(float(mean_absolute_error(y_test, preds)), 2)
            r2 = round(float(r2_score(y_test, preds)), 4)

            mlflow.set_tags(
                {
                    "dataset": csv_path.name,
                    "target": TARGET_COL,
                    "model_family": model_family,
                    "stage": "w9d1_da_experiment",
                }
            )
            mlflow.log_params(
                {
                    "model_name": run_name,
                    "test_size": test_size,
                    "random_state": random_state,
                    "train_rows": len(X_train),
                    "test_rows": len(X_test),
                    "feature_count": X.shape[1],
                    **hyperparams,
                }
            )
            mlflow.log_metrics(
                {
                    "rmse_inr": rmse,
                    "mae_inr": mae,
                    "r2_score": r2,
                    "train_time_sec": train_sec,
                }
            )

            # Log top features and model artifact inside a clean temp directory
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp = Path(tmpdir)
                imp_path = tmp / "top_features.csv"
                _extract_feature_importance(pipe).to_csv(imp_path, index=False)
                mlflow.log_artifact(str(imp_path), artifact_path="analysis")

                sample_preds = pd.DataFrame(
                    {
                        "actual_gross_profit_inr": y_test.iloc[:15].values,
                        "predicted_gross_profit_inr": np.round(preds[:15], 2),
                    }
                )
                pred_path = tmp / "sample_predictions.csv"
                sample_preds.to_csv(pred_path, index=False)
                mlflow.log_artifact(str(pred_path), artifact_path="analysis")

            log_kwargs = {"serialization_format": mlflow.sklearn.SERIALIZATION_FORMAT_CLOUDPICKLE}
            if "name" in inspect.signature(mlflow.sklearn.log_model).parameters:
                mlflow.sklearn.log_model(pipe, name="model", **log_kwargs)
            else:
                mlflow.sklearn.log_model(pipe, artifact_path="model", **log_kwargs)

            results.append(
                {
                    "run_id": run.info.run_id,
                    "run_name": run_name,
                    "model_family": model_family,
                    "params": hyperparams,
                    "rmse_inr": rmse,
                    "mae_inr": mae,
                    "r2_score": r2,
                    "train_time_sec": train_sec,
                }
            )

    best = min(results, key=lambda r: r["rmse_inr"])
    summary = {
        "experiment_name": EXPERIMENT_NAME,
        "dataset": csv_path.name,
        "raw_rows": raw_rows,
        "clean_rows": clean_rows,
        "target": TARGET_COL,
        "best_run": best,
        "runs": results,
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    out = run_experiments()
    print(f"Experiment: {out['experiment_name']} ({out['clean_rows']} rows)")
    print("-" * 72)
    for r in out["runs"]:
        print(
            f"{r['run_name']:28s} | RMSE={r['rmse_inr']:10.2f} | MAE={r['mae_inr']:10.2f} | R2={r['r2_score']:.4f}"
        )
    print("-" * 72)
    print(f"Best run: {out['best_run']['run_name']} (run_id={out['best_run']['run_id']})")
    print(f"Saved summary: {SUMMARY_FILE}")
