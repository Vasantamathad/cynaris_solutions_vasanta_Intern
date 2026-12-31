import json
import sys
from pathlib import Path

import pytest
from mlflow import MlflowClient

W9D4_DIR = Path(__file__).resolve().parent
if str(W9D4_DIR) not in sys.path:
    sys.path.insert(0, str(W9D4_DIR))

from compare_versions import MODEL_NAME, compare_registered_versions, register_candidate_versions


def test_register_and_compare_four_model_versions(tmp_path):
    db_path = tmp_path / "mlflow.db"
    artifacts_dir = tmp_path / "mlruns"
    summary_path = tmp_path / "version_comparison.json"
    dashboard_path = tmp_path / "comparison_dashboard.html"

    uri = register_candidate_versions(db_path=db_path, artifacts_dir=artifacts_dir)
    out = compare_registered_versions(
        tracking_uri=uri,
        summary_path=summary_path,
        dashboard_path=dashboard_path,
    )

    assert out["registered_model"] == MODEL_NAME
    assert out["total_versions"] == 4
    assert summary_path.is_file()
    assert dashboard_path.is_file()

    saved = json.loads(summary_path.read_text(encoding="utf-8"))
    assert len(saved["versions"]) == 4

    html_text = dashboard_path.read_text(encoding="utf-8")
    assert MODEL_NAME in html_text
    assert "chart.js" in html_text.lower()

    client = MlflowClient(tracking_uri=uri)
    champ = client.get_model_version_by_alias(MODEL_NAME, "champion")
    assert str(champ.version) == str(out["champion_version"])


def test_compare_without_registered_versions_reports_clear_error(monkeypatch, tmp_path):
    class EmptyModelRegistry:
        def __init__(self, tracking_uri):
            pass

        def search_model_versions(self, filter_string):
            return []

    monkeypatch.setattr("compare_versions.MlflowClient", EmptyModelRegistry)

    with pytest.raises(ValueError, match="No registered versions found"):
        compare_registered_versions(
            tracking_uri="sqlite:///unused.db",
            summary_path=tmp_path / "summary.json",
            dashboard_path=tmp_path / "dashboard.html",
        )
