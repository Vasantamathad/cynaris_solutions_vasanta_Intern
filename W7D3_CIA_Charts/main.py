"""CLI verification script exporting Plotly HTML charts and ECharts JSON specs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from chart_engine import CHART_BUILDERS, DEFAULT_CSV_PATH, load_csv_file  # noqa: E402


def main() -> int:
    df = load_csv_file(DEFAULT_CSV_PATH)
    reports_dir = PACKAGE_DIR / "reports"
    plotly_dir = reports_dir / "plotly_html"
    echarts_dir = reports_dir / "echarts_json"
    plotly_dir.mkdir(parents=True, exist_ok=True)
    echarts_dir.mkdir(parents=True, exist_ok=True)

    summary = []
    for key, builder in CHART_BUILDERS.items():
        bundle = builder(df)
        fig = bundle.pop("plotly_figure")

        html_path = plotly_dir / f"{key}.html"
        fig.write_html(str(html_path), include_plotlyjs="cdn")

        json_path = echarts_dir / f"{key}.json"
        json_path.write_text(json.dumps(bundle["echarts_option"], indent=2), encoding="utf-8")

        summary.append(
            {
                "chart_key": key,
                "title": bundle["title"],
                "rows_used": bundle["rows_used"],
                "plotly_html": str(html_path.relative_to(PACKAGE_DIR)),
                "echarts_json": str(json_path.relative_to(PACKAGE_DIR)),
            }
        )
        print(f"Generated {key}: {bundle['title']} ({bundle['rows_used']} points)")

    summary_path = reports_dir / "charts_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved chart summary to {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
