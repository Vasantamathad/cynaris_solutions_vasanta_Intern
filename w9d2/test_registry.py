import json
import sys
from pathlib import Path

import mlflow
from mlflow import MlflowClient

W9D2_DIR = Path(__file__).resolve().parent
if str(W9D2_DIR) not in sys.path:
    sys.path.insert(0, str(W9D2_DIR))

from registry import MODEL_NAME, load_data, run_registry_workflow  # noqa: E402


def test_model_registry_versions_aliases_and_load(tmp_path):
    db_path = tmp_path / "mlflow.db"
    artifacts_dir = tmp_path / "mlruns"
    summary_path = tmp_path / "registry_summary.json"

    out = run_registry_workflow(
        db_path=db_path,
        artifacts_dir=artifacts_dir,
        summary_path=summary_path,
    )

    assert out["registered_model"] == MODEL_NAME
    assert len(out["versions"]) == 2
    assert summary_path.is_file()

    saved = json.loads(summary_path.read_text(encoding="utf-8"))
    assert saved["champion_uri"] == f"models:/{MODEL_NAME}@champion"

    mlflow.set_tracking_uri(out["tracking_uri"])
    client = MlflowClient(tracking_uri=out["tracking_uri"])
    champ_ver = client.get_model_version_by_alias(MODEL_NAME, "champion")
    chal_ver = client.get_model_version_by_alias(MODEL_NAME, "challenger")
    assert str(champ_ver.version) == str(out["champion_version"])
    assert str(chal_ver.version) == str(out["challenger_version"])
    assert str(champ_ver.version) != str(chal_ver.version)

    model = mlflow.sklearn.load_model(out["champion_uri"])
    X, _ = load_data()
    preds = model.predict(X.iloc[:3])
    assert len(preds) == 3
