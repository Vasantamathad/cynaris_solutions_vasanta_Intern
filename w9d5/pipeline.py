import html
import inspect
import json
import math
import tempfile
import time
from pathlib import Path

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from mlflow import MlflowClient
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET = BASE_DIR.parent / "da_b2b_orders.csv"
DEFAULT_DB = BASE_DIR / "mlflow.db"
DEFAULT_ARTIFACTS = BASE_DIR / "mlruns"
SUMMARY_FILE = BASE_DIR / "pipeline_summary.json"
DASHBOARD_FILE = BASE_DIR / "pipeline_dashboard.html"

EXPERIMENT_NAME = "CIA_W9_Tracked_DA_Pipeline"
MODEL_NAME = "export_profit_w9_pipeline"

NUMERIC_FEATURES = [
    "order_quantity",
    "order_value_inr_booked",
    "cogs_inr",
    "shipping_cost_inr",
    "customs_handling_inr",
    "transit_days",
    "compliance_delay_days",
    "fx_drift_pct",
    "cost_to_booked_ratio",
]

CATEGORICAL_FEATURES = [
    "shipping_mode",
    "origin_port",
    "settlement_currency",
    "compliance_status",
]

TARGET_COL = "gross_profit_inr"


def prepare_dataset(csv_path: Path = DEFAULT_DATASET):
    df = pd.read_csv(csv_path)
    df.columns = [str(c).strip() for c in df.columns]

    df["fx_drift_pct"] = (
        (df["settlement_fx_rate"] - df["booking_fx_rate"])
        / df["booking_fx_rate"].replace(0, np.nan)
    ).fillna(0.0) * 100.0
    df["cost_to_booked_ratio"] = (
        df["total_cost_inr"] / df["order_value_inr_booked"].replace(0, np.nan)
    ).fillna(0.0)

    needed = ["order_id"] + NUMERIC_FEATURES + CATEGORICAL_FEATURES + [TARGET_COL]
    clean = df[needed].dropna(subset=[TARGET_COL]).copy()

    train_val_df, ab_holdout_df = train_test_split(clean, test_size=0.2, random_state=42)
    train_df, val_df = train_test_split(train_val_df, test_size=0.25, random_state=42)
    return train_df, val_df, ab_holdout_df, len(df), len(clean)


def build_pipeline(estimator):
    num_pipe = Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())])
    cat_pipe = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("encoder", OneHotEncoder(handle_unknown="ignore"))])
    prep = ColumnTransformer([("num", num_pipe, NUMERIC_FEATURES), ("cat", cat_pipe, CATEGORICAL_FEATURES)])
    return Pipeline([("prep", prep), ("model", estimator)])


def _log_top_features(pipe: Pipeline):
    prep = pipe.named_steps["prep"]
    model = pipe.named_steps["model"]
    names = list(prep.get_feature_names_out())
    if hasattr(model, "feature_importances_"):
        scores = model.feature_importances_
    elif hasattr(model, "coef_"):
        scores = np.abs(np.ravel(model.coef_))
    else:
        scores = np.zeros(len(names))

    top_df = pd.DataFrame({"feature": names, "importance": scores}).sort_values("importance", ascending=False).head(10)
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "top_features.csv"
        top_df.to_csv(out_path, index=False)
        mlflow.log_artifact(str(out_path), artifact_path="analysis")


def _evaluate_regression(y_true, y_pred):
    rmse = round(math.sqrt(mean_squared_error(y_true, y_pred)), 2)
    mae = round(float(mean_absolute_error(y_true, y_pred)), 2)
    r2 = round(float(r2_score(y_true, y_pred)), 4)
    abs_err = np.abs(np.asarray(y_true) - np.asarray(y_pred))
    pct_err = abs_err / np.maximum(np.abs(np.asarray(y_true)), 1.0)
    within_10pct = round(float((pct_err <= 0.10).mean()) * 100.0, 2)
    return rmse, mae, r2, within_10pct, abs_err


def _write_dashboard_html(summary: dict, dashboard_path: Path):
    runs = summary["experiment_runs"]
    labels_json = json.dumps([f"v{r['version']} ({r['algorithm']})" for r in runs])
    rmse_json = json.dumps([r["rmse_inr"] for r in runs])
    r2_json = json.dumps([r["r2_score"] for r in runs])

    rows_html = []
    for r in runs:
        rows_html.append(
            "<tr>"
            f"<td>v{html.escape(str(r['version']))}</td>"
            f"<td>{html.escape(r['run_name'])}</td>"
            f"<td>{html.escape(r['algorithm'])}</td>"
            f"<td>{r['rmse_inr']:,.2f}</td>"
            f"<td>{r['mae_inr']:,.2f}</td>"
            f"<td>{r['r2_score']:.4f}</td>"
            f"<td>{html.escape(r['alias'])}</td>"
            "</tr>"
        )

    ab = summary["ab_holdout"]
    page = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>W9D5 - Tracked DA Experiment Pipeline</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body {{ font-family: Arial, sans-serif; max-width: 1080px; margin: 24px auto; padding: 0 16px; background: #f8fafc; color: #1e293b; }}
    .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 16px; }}
    .kpi {{ background: #f1f5f9; padding: 12px; border-radius: 6px; }}
    .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px; text-align: left; }}
    th {{ background: #e2e8f0; }}
    @media (max-width: 800px) {{ .kpis, .charts {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <h2>W9D5: Tracked DA Experiment Pipeline</h2>
  <p>Dataset: {html.escape(summary['dataset'])} ({summary['clean_rows']} rows) | Registered Model: {html.escape(summary['registered_model'])}</p>

  <div class="kpis">
    <div class="kpi"><strong>Models Tracked</strong><div>{len(runs)}</div></div>
    <div class="kpi"><strong>Champion Version</strong><div>v{html.escape(str(summary['champion_version']))}</div></div>
    <div class="kpi"><strong>Challenger Version</strong><div>v{html.escape(str(summary['challenger_version']))}</div></div>
    <div class="kpi"><strong>A/B p-value</strong><div>{ab['p_value']} ({html.escape(ab['decision'])})</div></div>
  </div>

  <div class="card">
    <h3>Registered Model Versions Comparison</h3>
    <table>
      <thead>
        <tr>
          <th>Version</th>
          <th>Run Name</th>
          <th>Algorithm</th>
          <th>RMSE (INR)</th>
          <th>MAE (INR)</th>
          <th>R2</th>
          <th>Alias</th>
        </tr>
      </thead>
      <tbody>{"".join(rows_html)}</tbody>
    </table>
  </div>

  <div class="charts">
    <div class="card"><canvas id="rmseChart"></canvas></div>
    <div class="card"><canvas id="r2Chart"></canvas></div>
  </div>

  <script>
    const labels = {labels_json};
    new Chart(document.getElementById("rmseChart"), {{
      type: "bar",
      data: {{ labels: labels, datasets: [{{ label: "Validation RMSE (INR)", data: {rmse_json}, backgroundColor: "#0f766e" }}] }}
    }});
    new Chart(document.getElementById("r2Chart"), {{
      type: "bar",
      data: {{ labels: labels, datasets: [{{ label: "Validation R2", data: {r2_json}, backgroundColor: "#1d4ed8" }}] }}
    }});
  </script>
</body>
</html>
"""
    dashboard_path.write_text(page, encoding="utf-8")


def run_tracked_da_pipeline(
    csv_path: Path = DEFAULT_DATASET,
    db_path: Path = DEFAULT_DB,
    artifacts_dir: Path = DEFAULT_ARTIFACTS,
    summary_path: Path = SUMMARY_FILE,
    dashboard_path: Path = DASHBOARD_FILE,
):
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    tracking_uri = f"sqlite:///{db_path.resolve().as_posix()}"
    mlflow.set_tracking_uri(tracking_uri)

    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=artifacts_dir.resolve().as_uri())
    mlflow.set_experiment(EXPERIMENT_NAME)

    train_df, val_df, ab_holdout_df, raw_rows, clean_rows = prepare_dataset(csv_path)
    feature_cols = NUMERIC_FEATURES + CATEGORICAL_FEATURES
    X_train, y_train = train_df[feature_cols], train_df[TARGET_COL].astype(float)
    X_val, y_val = val_df[feature_cols], val_df[TARGET_COL].astype(float)

    candidates = [
        ("linear_baseline", LinearRegression(), {"algorithm": "LinearRegression"}),
        ("ridge_alpha_10", Ridge(alpha=10.0, random_state=42), {"algorithm": "Ridge", "alpha": 10.0}),
        ("gbr_150_trees", GradientBoostingRegressor(n_estimators=150, learning_rate=0.08, max_depth=4, random_state=42), {"algorithm": "GradientBoostingRegressor", "n_estimators": 150, "learning_rate": 0.08}),
    ]

    client = MlflowClient(tracking_uri=tracking_uri)
    use_name_param = "name" in inspect.signature(mlflow.sklearn.log_model).parameters
    tracked_runs = []

    for run_name, estimator, params in candidates:
        pipe = build_pipeline(estimator)
        with mlflow.start_run(run_name=run_name) as run:
            t0 = time.perf_counter()
            pipe.fit(X_train, y_train)
            train_sec = round(time.perf_counter() - t0, 4)

            preds = pipe.predict(X_val)
            rmse, mae, r2, within_10, _ = _evaluate_regression(y_val, preds)

            mlflow.set_tags({"stage": "training_and_registration", "dataset": csv_path.name})
            mlflow.log_params({"train_rows": len(X_train), "val_rows": len(X_val), **params})
            mlflow.log_metrics({"rmse_inr": rmse, "mae_inr": mae, "r2_score": r2, "within_10pct_rate": within_10, "train_time_sec": train_sec})
            _log_top_features(pipe)

            if use_name_param:
                info = mlflow.sklearn.log_model(
                    pipe,
                    name="model",
                    serialization_format=mlflow.sklearn.SERIALIZATION_FORMAT_CLOUDPICKLE,
                    registered_model_name=MODEL_NAME,
                )
            else:
                info = mlflow.sklearn.log_model(
                    pipe,
                    artifact_path="model",
                    serialization_format=mlflow.sklearn.SERIALIZATION_FORMAT_CLOUDPICKLE,
                    registered_model_name=MODEL_NAME,
                )

            ver = getattr(info, "registered_model_version", None)
            if ver is None:
                matched = client.search_model_versions(f"name='{MODEL_NAME}'")
                ver = max(int(v.version) for v in matched)
            ver = str(ver)

            client.update_model_version(
                name=MODEL_NAME,
                version=ver,
                description=f"{run_name} (RMSE={rmse}, R2={r2})",
            )
            tracked_runs.append(
                {
                    "version": ver,
                    "run_id": run.info.run_id,
                    "run_name": run_name,
                    "algorithm": params["algorithm"],
                    "rmse_inr": rmse,
                    "mae_inr": mae,
                    "r2_score": r2,
                    "within_10pct_rate": within_10,
                    "train_time_sec": train_sec,
                    "alias": "candidate",
                }
            )

    ranked = sorted(tracked_runs, key=lambda r: r["rmse_inr"])
    champion = ranked[0]
    challenger = ranked[1]
    champion["alias"] = "champion"
    challenger["alias"] = "challenger"

    client.set_registered_model_alias(MODEL_NAME, "champion", champion["version"])
    client.set_registered_model_alias(MODEL_NAME, "challenger", challenger["version"])

    # Stage 4: Load @champion and @challenger from registry and run A/B holdout test
    champ_model = mlflow.sklearn.load_model(f"models:/{MODEL_NAME}@champion")
    chal_model = mlflow.sklearn.load_model(f"models:/{MODEL_NAME}@challenger")

    ab_a_df, ab_b_df = train_test_split(ab_holdout_df, test_size=0.5, random_state=42)
    a_rmse, a_mae, a_r2, a_w10, a_err = _evaluate_regression(ab_a_df[TARGET_COL].astype(float), champ_model.predict(ab_a_df[feature_cols]))
    b_rmse, b_mae, b_r2, b_w10, b_err = _evaluate_regression(ab_b_df[TARGET_COL].astype(float), chal_model.predict(ab_b_df[feature_cols]))

    t_stat, p_val = stats.ttest_ind(a_err, b_err, equal_var=False)
    t_stat = round(float(t_stat), 4)
    p_val = round(float(p_val), 6)
    significant = bool(p_val < 0.05)
    decision = "champion_confirmed" if not significant or a_mae <= b_mae else "challenger_outperformed"

    with mlflow.start_run(run_name="ab_holdout_validation") as ab_parent:
        mlflow.set_tags({"stage": "ab_holdout_validation", "decision": decision})
        mlflow.log_params({"champion_version": champion["version"], "challenger_version": challenger["version"], "holdout_rows": len(ab_holdout_df)})
        mlflow.log_metrics({"welch_t_stat": t_stat, "p_value": p_val, "is_significant": int(significant)})

        with mlflow.start_run(run_name="ab_champion_group", nested=True):
            mlflow.log_params({"version": champion["version"], "sample_size": len(ab_a_df)})
            mlflow.log_metrics({"rmse_inr": a_rmse, "mae_inr": a_mae, "r2_score": a_r2, "within_10pct_rate": a_w10})

        with mlflow.start_run(run_name="ab_challenger_group", nested=True):
            mlflow.log_params({"version": challenger["version"], "sample_size": len(ab_b_df)})
            mlflow.log_metrics({"rmse_inr": b_rmse, "mae_inr": b_mae, "r2_score": b_r2, "within_10pct_rate": b_w10})

        ab_parent_id = ab_parent.info.run_id

    summary = {
        "tracking_uri": tracking_uri,
        "experiment_name": EXPERIMENT_NAME,
        "registered_model": MODEL_NAME,
        "dataset": csv_path.name,
        "raw_rows": raw_rows,
        "clean_rows": clean_rows,
        "split_sizes": {"train": len(train_df), "val": len(val_df), "ab_holdout": len(ab_holdout_df)},
        "champion_version": champion["version"],
        "challenger_version": challenger["version"],
        "experiment_runs": tracked_runs,
        "ab_holdout": {
            "parent_run_id": ab_parent_id,
            "t_statistic": t_stat,
            "p_value": p_val,
            "is_significant": significant,
            "decision": decision,
            "champion_metrics": {"version": champion["version"], "rmse_inr": a_rmse, "mae_inr": a_mae, "r2_score": a_r2, "within_10pct_rate": a_w10},
            "challenger_metrics": {"version": challenger["version"], "rmse_inr": b_rmse, "mae_inr": b_mae, "r2_score": b_r2, "within_10pct_rate": b_w10},
        },
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _write_dashboard_html(summary, dashboard_path)
    return summary


if __name__ == "__main__":
    out = run_tracked_da_pipeline()
    print(f"Pipeline complete on {out['dataset']} ({out['clean_rows']} rows)")
    for r in out["experiment_runs"]:
        print(f"v{r['version']} | {r['run_name']:18s} | RMSE={r['rmse_inr']:10.2f} | R2={r['r2_score']:.4f} | {r['alias']}")
    ab = out["ab_holdout"]
    print(f"A/B holdout p-value={ab['p_value']}, decision={ab['decision']}")
    print(f"Saved JSON: {SUMMARY_FILE}")
    print(f"Saved HTML: {DASHBOARD_FILE}")
