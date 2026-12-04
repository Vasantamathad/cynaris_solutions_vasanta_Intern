"""
Unit and integration tests for the W5D5 AI-Powered EDA pipeline.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import main as w5d5  # noqa: E402


def test_build_enriched_dataset_integrity(tmp_path: Path) -> None:
    """Verify DuckDB join + Polars feature engineering on the 1,250-row B2B dataset."""
    out_csv = tmp_path / "enriched.csv"
    df_pl = w5d5.build_enriched_dataset(output_csv=out_csv)

    assert out_csv.exists()
    assert df_pl.height == 1250
    for expected_col in (
        "company_name",
        "customer_region",
        "client_tier",
        "product_category",
        "order_year",
        "delivery_delay_days",
        "total_weight_kg",
        "shipping_cost_pct",
        "is_late_or_delayed",
        "is_compliance_exception",
    ):
        assert expected_col in df_pl.columns

    # Zero orphaned joins on customer or product foreign keys
    assert df_pl["company_name"].null_count() == 0
    assert df_pl["product_category"].null_count() == 0

    # Accounting invariant: realized revenue - total cost == gross profit
    diff = (
        df_pl["order_value_inr_realized"] - df_pl["total_cost_inr"] - df_pl["gross_profit_inr"]
    ).abs()
    assert float(diff.max()) < 0.05


def test_quality_profile_and_ai_questions(tmp_path: Path) -> None:
    """Verify data quality profiling and all 5 DuckDB-backed AI-EDA business queries."""
    df_pl = w5d5.build_enriched_dataset(output_csv=tmp_path / "enriched.csv")
    profile_df = w5d5.profile_data_quality(df_pl, output_csv=tmp_path / "profile.csv")

    assert len(profile_df) == df_pl.width
    assert (tmp_path / "profile.csv").exists()

    df_pd = pd.DataFrame(df_pl.to_dicts())
    qa_results = w5d5.run_ai_eda_questions(df_pd)

    assert len(qa_results) == 5
    for item in qa_results:
        assert not item["table"].empty

    # Total orders summed across Q3 origin ports must equal 1,250
    assert int(qa_results[2]["table"]["total_orders"].sum()) == 1250
    # Q4 returns top 5 country x client_tier segments
    assert len(qa_results[3]["table"]) == 5

    mode, narrative = w5d5.synthesize_ai_narrative(df_pd, qa_results)
    assert len(mode) > 0
    assert "INR" in narrative


def test_chart_generation_and_report_export(tmp_path: Path) -> None:
    """Verify all 4 matplotlib/seaborn charts generate cleanly into a temp directory."""
    df_pl = w5d5.build_enriched_dataset(output_csv=tmp_path / "enriched.csv")
    df_pd = pd.DataFrame(df_pl.to_dicts())

    charts_dir = tmp_path / "charts"
    created = w5d5.generate_executive_charts(df_pd, charts_dir=charts_dir)

    assert len(created) == 4
    for png_path in created:
        assert png_path.exists()
        assert png_path.stat().st_size > 1024
        assert np.isfinite(png_path.stat().st_size)
