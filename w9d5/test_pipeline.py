import json
import sys
from pathlib import Path

import mlflow
from mlflow import MlflowClient

W9D5_DIR = Path(__file__).resolve().parent
if str(W9D5_DIR) not in sys.path:
    sys.path.insert(0, str(W9D5_DIR))

from pipeline import EXPERIMENT_NAME, MODEL_NAME, run_tracked_da_pipeline


def test_end_to_end_tracked_da_pipeline(tmp_path):
    db_path = tmp_path / "mlflow.db"
    artifacts_dir = tmp_path / "mlruns"
    summary_path = tmp_path / "pipeline_summary.json"
    dashboard_path = tmp_path / "pipeline_dashboard.html"

    out = run_tracked_da_pipeline(
        db_path=db_path,
        artifacts_dir=artifacts_dir,
        summary_path=summary_path,
        dashboard_path=dashboard_path,
    )

    assert out["experiment_name"] == EXPERIMENT_NAME
    assert out["registered_model"] == MODEL_NAME
    assert len(out["experiment_runs"]) == 3
    assert summary_path.is_file()
    assert dashboard_path.is_file()

    saved = json.loads(summary_path.read_text(encoding="utf-8"))
    assert saved["raw_rows"] == 1250
    assert 0.0 <= saved["ab_holdout"]["p_value"] <= 1.0

    html_text = dashboard_path.read_text(encoding="utf-8")
    assert MODEL_NAME in html_text
    assert "chart.js" in html_text.lower()

    mlflow.set_tracking_uri(out["tracking_uri"])
    exp = mlflow.get_experiment_by_name(EXPERIMENT_NAME)
    assert exp is not None
    runs_df = mlflow.search_runs(experiment_ids=[exp.experiment_id])
    assert len(runs_df) == 6

    client = MlflowClient(tracking_uri=out["tracking_uri"])
    champ = client.get_model_version_by_alias(MODEL_NAME, "champion")
    chal = client.get_model_version_by_alias(MODEL_NAME, "challenger")
    assert str(champ.version) == str(out["champion_version"])
    assert str(chal.version) == str(out["challenger_version"])
