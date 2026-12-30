import json
import sys
from pathlib import Path

import mlflow
from mlflow import MlflowClient

W9D3_DIR = Path(__file__).resolve().parent
if str(W9D3_DIR) not in sys.path:
    sys.path.insert(0, str(W9D3_DIR))

from ab_test_tracking import EXPERIMENT_NAME, run_ab_test  # noqa: E402


def test_ab_test_parent_and_nested_runs_logged(tmp_path):
    db_path = tmp_path / "mlflow.db"
    artifacts_dir = tmp_path / "mlruns"
    summary_path = tmp_path / "ab_test_summary.json"

    out = run_ab_test(
        db_path=db_path,
        artifacts_dir=artifacts_dir,
        summary_path=summary_path,
    )

    assert out["experiment_name"] == EXPERIMENT_NAME
    assert summary_path.is_file()
    assert set(out["variants"].keys()) == {"A", "B"}

    saved = json.loads(summary_path.read_text(encoding="utf-8"))
    st = saved["statistical_test"]
    assert 0.0 <= st["p_value"] <= 1.0
    assert st["decision"] in {
        "variant_A_control",
        "variant_B_treatment",
        "no_significant_difference_keep_A",
    }

    mlflow.set_tracking_uri(out["tracking_uri"])
    exp = mlflow.get_experiment_by_name(EXPERIMENT_NAME)
    assert exp is not None

    runs_df = mlflow.search_runs(experiment_ids=[exp.experiment_id])
    # 1 parent summary run + 2 nested variant runs (A and B)
    assert len(runs_df) == 3

    client = MlflowClient(tracking_uri=out["tracking_uri"])
    artifacts = [a.path for a in client.list_artifacts(out["parent_run_id"], "ab_analysis")]
    assert "ab_analysis/ab_test_results.csv" in artifacts
