import html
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
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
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
SUMMARY_FILE = BASE_DIR / "version_comparison.json"
DASHBOARD_FILE = BASE_DIR / "comparison_dashboard.html"

EXPERIMENT_NAME = "CIA_DA_Model_Version_Comparison"
MODEL_NAME = "export_profit_comparison_model"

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


def register_candidate_versions(
    csv_path: Path = DEFAULT_DATASET,
    db_path: Path = DEFAULT_DB,
    artifacts_dir: Path = DEFAULT_ARTIFACTS,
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
        ("v1_linear_baseline", LinearRegression(), {"algorithm": "LinearRegression"}),
        ("v2_ridge_alpha_10", Ridge(alpha=10.0, random_state=42), {"algorithm": "Ridge", "alpha": 10.0}),
        ("v3_rf_120_trees", RandomForestRegressor(n_estimators=120, max_depth=8, random_state=42), {"algorithm": "RandomForestRegressor", "n_estimators": 120, "max_depth": 8}),
        ("v4_gbr_150_trees", GradientBoostingRegressor(n_estimators=150, learning_rate=0.08, max_depth=4, random_state=42), {"algorithm": "GradientBoostingRegressor", "n_estimators": 150, "learning_rate": 0.08}),
    ]

    client = MlflowClient(tracking_uri=tracking_uri)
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
            client.set_model_version_tag(MODEL_NAME, str(ver), "run_label", run_name)

    return tracking_uri


def compare_registered_versions(
    tracking_uri: str,
    summary_path: Path = SUMMARY_FILE,
    dashboard_path: Path = DASHBOARD_FILE,
):
    client = MlflowClient(tracking_uri=tracking_uri)
    versions = client.search_model_versions(f"name='{MODEL_NAME}'")
    if not versions:
        raise ValueError(f"No registered versions found for model '{MODEL_NAME}'.")

    rows = []
    for mv in versions:
        ver_str = str(mv.version)
        run = client.get_run(mv.run_id)
        metrics = run.data.metrics
        params = run.data.params
        tags = mv.tags or {}
        rows.append(
            {
                "version": ver_str,
                "version_num": int(mv.version),
                "run_id": mv.run_id,
                "label": tags.get("run_label", run.info.run_name or f"v{ver_str}"),
                "algorithm": params.get("algorithm", "unknown"),
                "rmse_inr": round(float(metrics["rmse_inr"]), 2),
                "mae_inr": round(float(metrics["mae_inr"]), 2),
                "r2_score": round(float(metrics["r2_score"]), 4),
            }
        )

    rows.sort(key=lambda item: (item["rmse_inr"], item["version_num"]))
    best_rmse = rows[0]["rmse_inr"]

    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx
        row["rmse_delta_vs_best"] = round(row["rmse_inr"] - best_rmse, 2)
        if idx == 1:
            row["alias"] = "champion"
        elif idx == 2:
            row["alias"] = "challenger"
        else:
            row["alias"] = "archived_candidate"

    client.set_registered_model_alias(MODEL_NAME, "champion", rows[0]["version"])
    if len(rows) > 1:
        client.set_registered_model_alias(MODEL_NAME, "challenger", rows[1]["version"])

    rows_by_version = sorted(rows, key=lambda item: item["version_num"])

    summary = {
        "tracking_uri": tracking_uri,
        "experiment_name": EXPERIMENT_NAME,
        "registered_model": MODEL_NAME,
        "total_versions": len(rows_by_version),
        "champion_version": rows[0]["version"],
        "challenger_version": rows[1]["version"] if len(rows) > 1 else None,
        "versions": rows_by_version,
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _write_dashboard_html(summary, dashboard_path)
    return summary


def _write_dashboard_html(summary: dict, dashboard_path: Path):
    versions = summary["versions"]
    challenger_version = summary["challenger_version"]
    challenger_display = (
        f"v{html.escape(str(challenger_version))}"
        if challenger_version is not None
        else "Not assigned"
    )
    labels_json = json.dumps([f"v{v['version']} ({v['algorithm']})" for v in versions])
    rmse_json = json.dumps([v["rmse_inr"] for v in versions])
    r2_json = json.dumps([v["r2_score"] for v in versions])

    table_rows = []
    for v in versions:
        table_rows.append(
            "<tr>"
            f"<td>v{html.escape(v['version'])}</td>"
            f"<td>{html.escape(v['label'])}</td>"
            f"<td>{html.escape(v['algorithm'])}</td>"
            f"<td>{v['rmse_inr']:,.2f}</td>"
            f"<td>{v['mae_inr']:,.2f}</td>"
            f"<td>{v['r2_score']:.4f}</td>"
            f"<td>+{v['rmse_delta_vs_best']:,.2f}</td>"
            f"<td>{v['rank']}</td>"
            f"<td>{html.escape(v['alias'])}</td>"
            "</tr>"
        )

    page = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>W9D4 - MLflow Model Version Comparison Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body {{ font-family: Arial, sans-serif; max-width: 1080px; margin: 24px auto; padding: 0 16px; background: #f8fafc; color: #1e293b; }}
    .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 16px; }}
    .kpi {{ background: #f1f5f9; padding: 12px; border-radius: 6px; }}
    .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px; text-align: left; }}
    th {{ background: #e2e8f0; }}
    .table-scroll {{ overflow-x: auto; }}
    @media (max-width: 800px) {{ .kpis, .charts {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <h2>MLflow Dashboard: Model Version Comparison ({html.escape(summary['registered_model'])})</h2>
  <p>Experiment: {html.escape(summary['experiment_name'])} | Tracking Store: {html.escape(summary['tracking_uri'])}</p>

  <div class="kpis">
    <div class="kpi"><strong>Total Versions Compared</strong><div>{summary['total_versions']}</div></div>
    <div class="kpi"><strong>Champion Version</strong><div>v{html.escape(str(summary['champion_version']))}</div></div>
    <div class="kpi"><strong>Challenger Version</strong><div>{challenger_display}</div></div>
  </div>

  <div class="card">
    <h3>Version Comparison Matrix</h3>
    <div class="table-scroll">
    <table>
      <thead>
        <tr>
          <th>Version</th>
          <th>Run Label</th>
          <th>Algorithm</th>
          <th>RMSE (INR)</th>
          <th>MAE (INR)</th>
          <th>R2</th>
          <th>Delta vs Best RMSE</th>
          <th>Rank</th>
          <th>Alias</th>
        </tr>
      </thead>
      <tbody>
        {"".join(table_rows)}
      </tbody>
    </table>
    </div>
  </div>

  <div class="charts">
    <div class="card">
      <h3>Validation RMSE (INR) - Lower is Better</h3>
      <canvas id="rmseChart"></canvas>
    </div>
    <div class="card">
      <h3>R2 Score - Higher is Better</h3>
      <canvas id="r2Chart"></canvas>
    </div>
  </div>

  <script>
    const labels = {labels_json};
    new Chart(document.getElementById("rmseChart"), {{
      type: "bar",
      data: {{ labels: labels, datasets: [{{ label: "RMSE (INR)", data: {rmse_json}, backgroundColor: "#0f766e" }}] }}
    }});
    new Chart(document.getElementById("r2Chart"), {{
      type: "bar",
      data: {{ labels: labels, datasets: [{{ label: "R2 Score", data: {r2_json}, backgroundColor: "#1d4ed8" }}] }}
    }});
  </script>
</body>
</html>
"""
    dashboard_path.write_text(page, encoding="utf-8")


if __name__ == "__main__":
    uri = register_candidate_versions()
    out = compare_registered_versions(uri)
    print(f"Compared {out['total_versions']} versions of {out['registered_model']}:")
    for v in out["versions"]:
        print(
            f"v{v['version']} | {v['algorithm']:25s} | RMSE={v['rmse_inr']:10.2f} | "
            f"MAE={v['mae_inr']:9.2f} | R2={v['r2_score']:.4f} | rank={v['rank']} | alias={v['alias']}"
        )
    print(f"Saved JSON: {SUMMARY_FILE}")
    print(f"Saved HTML dashboard: {DASHBOARD_FILE}")
