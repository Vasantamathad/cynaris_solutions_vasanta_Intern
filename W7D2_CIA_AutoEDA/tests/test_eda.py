import sys
from pathlib import Path

W7D2_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = W7D2_DIR.parent
if str(W7D2_DIR) not in sys.path:
    sys.path.insert(0, str(W7D2_DIR))

from main import compute_summary, load_dataset


def test_load_indian_export_dataset():
    csv_path = REPO_ROOT / "da_b2b_orders.csv"
    assert csv_path.exists()
    df = load_dataset(csv_path)
    assert len(df) == 1250
    assert len(df.columns) == 31
    assert "order_value_inr_realized" in df.columns


def test_summary_metrics_match_expected_ranges():
    df = load_dataset(REPO_ROOT / "da_b2b_orders.csv")
    summary = compute_summary(df)
    assert summary["rows"] == 1250
    assert summary["total_realized_revenue_inr"] > 0
    assert 0 < summary["avg_profit_margin_pct"] < 100
    assert summary["compliance_exception_count"] == 198
    assert len(summary["top_3_countries_gross_profit_inr"]) == 3
