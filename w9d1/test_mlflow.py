import json
import sys
from pathlib import Path

import mlflow

W9D1_DIR = Path(__file__).resolve().parent
if str(W9D1_DIR) not in sys.path:
    sys.path.insert(0, str(W9D1_DIR))

from train_experiments import EXPERIMENT_NAME, load_and_prepare_data, run_experiments  # noqa: E402


def test_dataset_feature_preparation():
    X, y, raw_rows, clean_rows = load_and_prepare_data()
    assert raw_rows == 1250
    assert 0 < clean_rows <= raw_rows
    assert "fx_drift_pct" in X.columns
    assert len(y) == clean_rows


def test_mlflow_logs_four_runs_and_artifacts(tmp_path):
    mlruns_dir = tmp_path / "mlruns"
    db_path = tmp_path / "mlflow.db"
    tracking_uri = f"sqlite:///{db_path.resolve().as_posix()}"
    summary_path = tmp_path / "summary.json"

    summary = run_experiments(
        mlruns_dir=mlruns_dir,
        summary_path=summary_path,
        tracking_uri=tracking_uri,
    )
    assert summary["experiment_name"] == EXPERIMENT_NAME
    assert len(summary["runs"]) == 4
    assert summary_path.is_file()

    saved = json.loads(summary_path.read_text(encoding="utf-8"))
    assert saved["best_run"]["r2_score"] > 0.8

    mlflow.set_tracking_uri(tracking_uri)
    exp = mlflow.get_experiment_by_name(EXPERIMENT_NAME)
    assert exp is not None

    runs_df = mlflow.search_runs(experiment_ids=[exp.experiment_id])
    assert len(runs_df) == 4
    assert "metrics.rmse_inr" in runs_df.columns
    assert "metrics.mae_inr" in runs_df.columns
    assert "metrics.r2_score" in runs_df.columns
    assert "params.model_name" in runs_df.columns

    client = mlflow.tracking.MlflowClient()
    first_run_id = summary["runs"][0]["run_id"]
    artifacts = [a.path for a in client.list_artifacts(first_run_id)]
    assert "analysis" in artifacts
    analysis_files = [a.path for a in client.list_artifacts(first_run_id, "analysis")]
    assert "analysis/top_features.csv" in analysis_files
    assert "analysis/sample_predictions.csv" in analysis_files
