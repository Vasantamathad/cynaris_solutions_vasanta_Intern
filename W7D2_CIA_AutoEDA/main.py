import argparse
import gc
import json
import os
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV = BASE_DIR.parent / "da_b2b_orders.csv"
REPORTS_DIR = BASE_DIR / "reports"


def load_dataset(csv_path):
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")
    df = pd.read_csv(path)
    df.columns = [str(col).strip() for col in df.columns]
    return df


def compute_summary(df):
    late_count = int((df["shipment_status"] == "Delivered Late").sum())
    flagged = df[df["compliance_status"] == "Exception Flagged"]
    port_fx = df.groupby("origin_port")["fx_gain_loss_inr"].sum().round(2).to_dict()
    top_countries = (
        df.groupby("destination_country")["gross_profit_inr"]
        .sum()
        .sort_values(ascending=False)
        .head(3)
        .round(2)
        .to_dict()
    )

    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "total_realized_revenue_inr": round(float(df["order_value_inr_realized"].sum()), 2),
        "avg_profit_margin_pct": round(float(df["profit_margin_pct"].mean()), 2),
        "delivered_late_count": late_count,
        "delivered_late_pct": round((late_count / len(df)) * 100, 2),
        "compliance_exception_count": int(len(flagged)),
        "compliance_exception_pct": round((len(flagged) / len(df)) * 100, 2),
        "flagged_avg_transit_days": round(float(flagged["transit_days"].mean()), 2),
        "fx_gain_loss_by_port_inr": {k: float(v) for k, v in port_fx.items()},
        "top_3_countries_gross_profit_inr": {k: float(v) for k, v in top_countries.items()},
    }


def run_autoviz(csv_path, output_dir):
    from autoviz import AutoViz_Class

    output_dir.mkdir(parents=True, exist_ok=True)
    av = AutoViz_Class()
    av.AutoViz(
        filename=str(csv_path),
        sep=",",
        depVar="",
        dfte=None,
        header=0,
        verbose=1,
        lowess=False,
        chart_format="html",
        max_rows_analyzed=150000,
        max_cols_analyzed=35,
        save_plot_dir=str(output_dir),
    )
    html_files = sorted(str(p.relative_to(BASE_DIR)) for p in output_dir.rglob("*.html"))
    return html_files


def run_sweetviz(df, output_html):
    import sweetviz as sv

    output_html.parent.mkdir(parents=True, exist_ok=True)
    report = sv.analyze(df)
    report.show_html(filepath=str(output_html), open_browser=False)
    return str(output_html.relative_to(BASE_DIR))


def run_ydata_profiling(df, output_html):
    from ydata_profiling import ProfileReport

    output_html.parent.mkdir(parents=True, exist_ok=True)
    profile = ProfileReport(df, title="W7D2 Indian B2B Export Orders Profile", minimal=True)
    profile.to_file(output_html)
    return str(output_html.relative_to(BASE_DIR))


def main():
    parser = argparse.ArgumentParser(description="W7D2 Auto EDA runner for Indian B2B export CSV")
    parser.add_argument("--csv", default=str(DEFAULT_CSV), help="Path to input CSV file")
    parser.add_argument(
        "--with-ydata",
        action="store_true",
        help="Also generate a ydata-profiling HTML report if installed",
    )
    args = parser.parse_args()

    csv_path = Path(args.csv).resolve()
    df = load_dataset(csv_path)
    print(f"Loaded {csv_path.name}: {len(df)} rows, {len(df.columns)} columns")

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = compute_summary(df)
    summary_path = REPORTS_DIR / "eda_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved summary metrics to {summary_path}")

    sweetviz_path = REPORTS_DIR / "sweetviz_report.html"
    run_sweetviz(df, sweetviz_path)
    print(f"SweetViz report saved to {sweetviz_path}")
    gc.collect()

    autoviz_dir = REPORTS_DIR / "autoviz_html"
    autoviz_files = run_autoviz(csv_path, autoviz_dir)
    print(f"AutoViz exported {len(autoviz_files)} HTML files in {autoviz_dir}")

    if args.with_ydata:
        ydata_path = REPORTS_DIR / "ydata_profile.html"
        run_ydata_profiling(df, ydata_path)
        print(f"ydata-profiling report saved to {ydata_path}")


if __name__ == "__main__":
    main()
