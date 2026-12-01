"""
W5D2: AutoViz & SweetViz — Automated EDA Reports

Loads and cleans the Indian Startup Funding dataset, exports interactive HTML
EDA reports using both AutoViz and SweetViz, extracts real dataset insights,
and writes an analytical comparison and stakeholder recommendation report.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Compatibility shim for SweetViz when running with newer NumPy releases
if not hasattr(np, "VisibleDeprecationWarning"):
    np.VisibleDeprecationWarning = DeprecationWarning  # type: ignore[attr-defined]

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_FILE = BASE_DIR / "data" / "indian_startup_funding.csv"
FALLBACK_W5D1_DATA_FILE = BASE_DIR.parent / "W5D1_PandasAI" / "data" / "indian_startup_funding.csv"

RESULTS_DIR = BASE_DIR / "results"
AUTOVIZ_DIR = RESULTS_DIR / "autoviz_plots"
AUTOVIZ_INDEX_HTML = RESULTS_DIR / "autoviz_report.html"
SWEETVIZ_HTML = RESULTS_DIR / "sweetviz_report.html"
COMPARISON_MD = RESULTS_DIR / "eda_comparison_report.md"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "eda_log.txt"

RAW_TO_CLEAN_COLUMNS: dict[str, str] = {
    "sr no": "sr_no",
    "date dd/mm/yyyy": "date",
    "startup name": "startup_name",
    "industry vertical": "industry_vertical",
    "subvertical": "sub_vertical",
    "city location": "city_location",
    "investors name": "investors_name",
    "investmentntype": "investment_type",
    "investment type": "investment_type",
    "amount in usd": "amount_usd",
    "remarks": "remarks",
}

CITY_NORMALIZATION_MAP: dict[str, str] = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "gurugram": "Gurgaon",
    "gurgaon": "Gurgaon",
    "nw delhi": "New Delhi",
    "new delhi": "New Delhi",
    "ahemadabad": "Ahmedabad",
    "ahemdabad": "Ahmedabad",
    "ahmedabad": "Ahmedabad",
    "kolkatta": "Kolkata",
    "kolkata": "Kolkata",
    "bhubneswar": "Bhubaneswar",
    "bhubaneswar": "Bhubaneswar",
    "kormangala": "Koramangala",
}

INDUSTRY_NORMALIZATION_MAP: dict[str, str] = {
    "ecommerce": "E-Commerce",
    "e-commerce": "E-Commerce",
    "ecommece": "E-Commerce",
    "fintech": "FinTech",
    "fin-tech": "FinTech",
    "fiinance": "Finance",
    "edtech": "EdTech",
    "ed-tech": "EdTech",
    "saas": "SaaS",
}

INVESTMENT_TYPE_NORMALIZATION_MAP: dict[str, str] = {
    "privateequity": "Private Equity",
    "private equity": "Private Equity",
    "private equity round": "Private Equity Round",
    "seed / angle funding": "Seed / Angel Funding",
    "seed/angel funding": "Seed / Angel Funding",
    "seed/ angel funding": "Seed / Angel Funding",
    "seed / angel funding": "Seed / Angel Funding",
    "seed funding": "Seed Funding",
    "debt-funding": "Debt Funding",
    "debt funding": "Debt Funding",
}


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w5d2_eda")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def resolve_dataset_path(logger: logging.Logger) -> Path:
    """Return local dataset path, falling back to W5D1 data path if needed."""
    if DEFAULT_DATA_FILE.exists() and DEFAULT_DATA_FILE.is_file():
        return DEFAULT_DATA_FILE
    if FALLBACK_W5D1_DATA_FILE.exists() and FALLBACK_W5D1_DATA_FILE.is_file():
        logger.info("Using dataset from W5D1 directory: %s", FALLBACK_W5D1_DATA_FILE)
        return FALLBACK_W5D1_DATA_FILE
    raise FileNotFoundError(
        f"Dataset not found at '{DEFAULT_DATA_FILE}' or '{FALLBACK_W5D1_DATA_FILE}'."
    )


def _clean_text_value(value: Any) -> Any:
    """Clean escaped UTF-8 literals, quotes, and missing placeholders."""
    if pd.isna(value):
        return np.nan
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "na"}:
        return np.nan

    text = (
        text.replace("\\\\xc2\\\\xa0", " ")
        .replace("\\xc2\\xa0", " ")
        .replace("\xc2\xa0", " ")
        .replace("\\\\xe2\\\\x80\\\\x99", "'")
        .replace("\\xe2\\x80\\x99", "'")
        .replace("\\n", " ")
        .replace("\\'", "'")
    )
    text = re.sub(r"\s+", " ", text).strip().strip('"').rstrip(",").strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "na"}:
        return np.nan
    return text


def _parse_amount_usd(value: Any) -> float:
    """Parse Indian comma-formatted USD strings to numeric float."""
    cleaned = _clean_text_value(value)
    if pd.isna(cleaned):
        return float("nan")
    text = str(cleaned).lower()
    if any(tok in text for tok in ("undisclosed", "unknown", "na")):
        return float("nan")
    numeric_str = re.sub(r"[^0-9.]", "", text)
    if not numeric_str or numeric_str.count(".") > 1:
        return float("nan")
    try:
        return float(numeric_str)
    except ValueError:
        return float("nan")


def _parse_funding_date(series: pd.Series) -> pd.Series:
    """Clean malformed date strings and parse dd/mm/yyyy dates."""
    def fix_date(val: Any) -> Any:
        cleaned = _clean_text_value(val)
        if pd.isna(cleaned):
            return np.nan
        text = str(cleaned).replace(".", "/").replace("//", "/")
        text = re.sub(r"^(\d{1,2}/\d{1,2})(\d{4})$", r"\1/\2", text)
        text = re.sub(r"/0(\d{2})$", r"/20\1", text)
        return text

    return pd.to_datetime(series.map(fix_date), dayfirst=True, errors="coerce")


def load_and_clean_dataset(csv_path: Path, logger: logging.Logger) -> pd.DataFrame:
    """Load CSV and prepare clean, SweetViz/AutoViz-friendly column types."""
    raw_df = pd.read_csv(csv_path, encoding="utf-8-sig")
    if raw_df.empty:
        raise ValueError(f"Dataset '{csv_path}' is empty.")

    logger.info("Loaded dataset '%s' (%d rows x %d cols).", csv_path, raw_df.shape[0], raw_df.shape[1])

    df = raw_df.copy()
    renamed = {
        col: RAW_TO_CLEAN_COLUMNS.get(
            re.sub(r"\s+", " ", str(col).strip().lower()),
            re.sub(r"[^a-z0-9]+", "_", str(col).strip().lower()).strip("_"),
        )
        for col in df.columns
    }
    df = df.rename(columns=renamed)

    for text_col in ("startup_name", "sub_vertical", "investors_name", "remarks"):
        if text_col in df.columns:
            df[text_col] = df[text_col].map(_clean_text_value)

    for col, mapping in (
        ("city_location", CITY_NORMALIZATION_MAP),
        ("industry_vertical", INDUSTRY_NORMALIZATION_MAP),
        ("investment_type", INVESTMENT_TYPE_NORMALIZATION_MAP),
    ):
        if col in df.columns:
            df[col] = df[col].map(_clean_text_value).map(
                lambda v, m=mapping: m.get(v.lower(), v) if isinstance(v, str) else v
            )

    if "sr_no" in df.columns:
        df["sr_no"] = pd.to_numeric(df["sr_no"], errors="coerce")

    if "amount_usd" in df.columns:
        df["amount_usd"] = df["amount_usd"].map(_parse_amount_usd)

    if "date" in df.columns:
        parsed_dates = _parse_funding_date(df["date"])
        df["year"] = parsed_dates.dt.year.astype("float64")
        df = df.drop(columns=["date"])

    # Replace any pd.NA with np.nan for SweetViz/AutoViz compatibility
    df = df.replace({pd.NA: np.nan})
    logger.info("Cleaned dataset ready for EDA (%d rows x %d cols).", df.shape[0], df.shape[1])
    return df


def apply_times_new_roman_to_html(html_path: Path) -> None:
    """Inject a Times New Roman stylesheet into an exported HTML file."""
    if not html_path.exists():
        return
    html_text = html_path.read_text(encoding="utf-8", errors="ignore")
    if 'id="times-new-roman-font"' in html_text:
        return
    style_block = (
        '<style id="times-new-roman-font">\n'
        '  html, body, p, div, span, h1, h2, h3, h4, h5, h6, td, th, a, li, label, select, input, button, table {\n'
        '    font-family: "Times New Roman", Times, serif !important;\n'
        "  }\n"
        "</style>\n"
    )
    if "</head>" in html_text:
        html_text = html_text.replace("</head>", f"{style_block}</head>", 1)
    elif "</HEAD>" in html_text:
        html_text = html_text.replace("</HEAD>", f"{style_block}</HEAD>", 1)
    else:
        html_text = f"{style_block}{html_text}"
    html_path.write_text(html_text, encoding="utf-8")


def run_autoviz_eda(
    df: pd.DataFrame,
    output_dir: Path,
    index_html_path: Path,
    logger: logging.Logger,
) -> tuple[list[Path], float]:
    """Run AutoViz with HTML output and generate a single clickable HTML index page."""
    output_dir.mkdir(parents=True, exist_ok=True)
    index_html_path.parent.mkdir(parents=True, exist_ok=True)

    # Filter to rows with valid numeric target amount_usd for AutoViz target plots
    eda_df = df.dropna(subset=["amount_usd"]).copy()
    start_time = time.perf_counter()

    from autoviz.AutoViz_Class import AutoViz_Class

    av = AutoViz_Class()
    logger.info("Running AutoViz (chart_format='html', depVar='amount_usd')...")
    av.AutoViz(
        filename="",
        sep=",",
        depVar="amount_usd",
        dfte=eda_df,
        header=0,
        verbose=2,
        lowess=False,
        chart_format="html",
        max_rows_analyzed=150000,
        max_cols_analyzed=30,
        save_plot_dir=str(output_dir),
    )

    elapsed = round(time.perf_counter() - start_time, 2)
    html_files = sorted(output_dir.rglob("*.html"))
    for plot_html in html_files:
        apply_times_new_roman_to_html(plot_html)

    links_html = "\n".join(
        f'<li><a href="autoviz_plots/{p.relative_to(output_dir).as_posix()}" target="_blank">'
        f"{p.relative_to(output_dir).as_posix()}</a></li>"
        for p in html_files
    )
    if not links_html:
        links_html = "<li>No individual HTML plot files were emitted by AutoViz.</li>"

    index_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>AutoViz EDA Report – Indian Startup Funding</title>
  <style>
    body {{ font-family: "Times New Roman", Times, serif; max-width: 900px; margin: 40px auto; line-height: 1.6; color: #1f2937; }}
    h1 {{ color: #0f172a; }}
    .meta {{ background: #f8fafc; padding: 12px 16px; border-left: 4px solid #2563eb; margin-bottom: 20px; }}
    ul {{ padding-left: 20px; }}
    li {{ margin: 6px 0; }}
    a {{ color: #2563eb; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <h1>AutoViz Automated EDA Report</h1>
  <div class="meta">
    <strong>Dataset:</strong> Indian Startup Funding ({len(eda_df)} disclosed funding rows)<br/>
    <strong>Target Variable:</strong> amount_usd<br/>
    <strong>Generated At:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}<br/>
    <strong>Execution Time:</strong> {elapsed}s<br/>
    <strong>Exported HTML Charts:</strong> {len(html_files)}
  </div>
  <h2>Generated Interactive Bokeh Charts</h2>
  <ul>
    {links_html}
  </ul>
</body>
</html>
"""
    index_html_path.write_text(index_content, encoding="utf-8")
    logger.info("AutoViz completed in %.2fs (%d HTML files). Index saved to '%s'.", elapsed, len(html_files), index_html_path)
    return html_files, elapsed


def run_sweetviz_eda(
    df: pd.DataFrame,
    output_html_path: Path,
    logger: logging.Logger,
) -> float:
    """Run SweetViz analysis and export a self-contained HTML report."""
    output_html_path.parent.mkdir(parents=True, exist_ok=True)
    start_time = time.perf_counter()

    import sweetviz as sv

    logger.info("Running SweetViz analyze() on full dataset (%d rows)...", len(df))
    # Use target_feat='amount_usd' on rows where target is numeric, or full df without target
    eda_df = df.copy()
    report = sv.analyze(eda_df)
    report.show_html(filepath=str(output_html_path), open_browser=False)
    apply_times_new_roman_to_html(output_html_path)

    elapsed = round(time.perf_counter() - start_time, 2)
    logger.info("SweetViz completed in %.2fs. HTML saved to '%s'.", elapsed, output_html_path)
    return elapsed


def compute_dataset_insights(df: pd.DataFrame) -> dict[str, Any]:
    """Compute exact quantitative metrics from the dataset to support EDA findings."""
    total_rows = int(len(df))
    missing_amounts = int(df["amount_usd"].isna().sum())
    missing_amount_pct = round((missing_amounts / total_rows) * 100, 1)

    disclosed = df["amount_usd"].dropna()
    median_usd = float(disclosed.median())
    mean_usd = float(disclosed.mean())
    max_usd = float(disclosed.max())
    skew_ratio = round(mean_usd / median_usd, 2) if median_usd else 0.0

    top_cities = df["city_location"].dropna().value_counts().head(3)
    top3_city_share = round((top_cities.sum() / df["city_location"].notna().sum()) * 100, 1)

    yearly_counts = df["year"].dropna().value_counts().sort_index()
    peak_deal_year = int(yearly_counts.idxmax())
    peak_deal_count = int(yearly_counts.max())

    return {
        "total_rows": total_rows,
        "missing_amounts": missing_amounts,
        "missing_amount_pct": missing_amount_pct,
        "disclosed_rows": int(len(disclosed)),
        "median_usd": median_usd,
        "mean_usd": mean_usd,
        "max_usd": max_usd,
        "skew_ratio": skew_ratio,
        "top_cities": top_cities.to_dict(),
        "top3_city_share": top3_city_share,
        "peak_deal_year": peak_deal_year,
        "peak_deal_count": peak_deal_count,
    }


def write_comparison_report(
    report_path: Path,
    insights: dict[str, Any],
    autoviz_files: list[Path],
    autoviz_seconds: float,
    sweetviz_seconds: float,
    logger: logging.Logger,
) -> None:
    """Write the W5D2 insights, ~100-word comparison, and stakeholder recommendation."""
    report_path.parent.mkdir(parents=True, exist_ok=True)

    comparison_paragraph = (
        "AutoViz and SweetViz both automate exploratory data analysis in seconds, yet they serve "
        "different analytical workflows. AutoViz automatically cleans high-cardinality features and "
        "produces rich interactive Bokeh charts (scatter, violin, bar, and correlation heatmaps) "
        "grouped by chart type, making it ideal for spotting outliers and skewed distributions quickly. "
        "However, it scatters outputs across multiple HTML files. SweetViz, by contrast, packages the "
        "entire dataset—summary statistics, missing-value percentages, distinct counts, histograms, "
        "and feature associations—into one polished, self-contained HTML dashboard. While SweetViz "
        "offers fewer plot varieties than AutoViz, its unified layout is far easier to read, share, "
        "and navigate without coding knowledge."
    )
    word_count = len(comparison_paragraph.split())

    top_city_text = ", ".join(f"{k} ({v} deals)" for k, v in insights["top_cities"].items())

    content = "\n".join(
        [
            "# W5D2: AutoViz & SweetViz – Automated EDA Comparison Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*",
            "",
            "## 1. Execution Summary",
            f"- **AutoViz Execution Time:** {autoviz_seconds}s ({len(autoviz_files)} HTML plot file(s) exported; master index at `results/autoviz_report.html`)",
            f"- **SweetViz Execution Time:** {sweetviz_seconds}s (single self-contained dashboard at `results/sweetviz_report.html`)",
            "",
            "## 2. Three Key Insights Identified from Automated EDA",
            f"1. **Extreme Right-Skew in Funding Amounts:** Across {insights['disclosed_rows']} disclosed funding rounds, the median deal size is `${insights['median_usd']:,.2f}` while the mean is `${insights['mean_usd']:,.2f}` ({insights['skew_ratio']}x higher than median), driven by mega-rounds up to `${insights['max_usd']:,.2f}`.",
            f"2. **High Missingness in Financial & Sub-Sector Columns:** `{insights['missing_amounts']}` of `{insights['total_rows']}` rows (`{insights['missing_amount_pct']}%`) have undisclosed or missing `amount_usd` values, meaning total-funding rankings reflect disclosed deals rather than all startup activity.",
            f"3. **Strong Geographic & Temporal Concentration:** The top 3 startup hubs—{top_city_text}—account for `{insights['top3_city_share']}%` of all deals with known cities, and startup deal volume peaked in `{insights['peak_deal_year']}` with `{insights['peak_deal_count']}` funding rounds.",
            "",
            f"## 3. AutoViz vs SweetViz Comparison (~{word_count} words)",
            comparison_paragraph,
            "",
            "## 4. Business Stakeholder Recommendation",
            "**Recommendation: SweetViz**",
            "",
            "For business stakeholders (founders, product managers, finance teams, and leadership), **SweetViz** is the stronger choice because:",
            "- **Single Shareable File:** Delivers one self-contained `sweetviz_report.html` file that opens cleanly in any browser via email or Slack—no folder of separate chart files needed.",
            "- **Executive Readability:** Displays missing-value %, category shares, min/median/max statistics, and visual distributions side by side in a clean card layout.",
            "- **Zero Statistical Overload:** Focuses on high-signal summaries and feature associations rather than overwhelming non-technical readers with dozens of raw diagnostic plots.",
            "- *(AutoViz remains a great companion for data analysts during technical deep-dives when exploring target relationships or outlier distributions.)*",
            "",
        ]
    )
    report_path.write_text(content, encoding="utf-8")
    logger.info("Saved W5D2 comparison report (%d-word comparison) to '%s'.", word_count, report_path)


def main() -> int:
    """Run the complete W5D2 AutoViz & SweetViz pipeline."""
    logger = configure_logging(LOG_FILE)
    logger.info("Starting W5D2 AutoViz & SweetViz pipeline.")

    try:
        csv_path = resolve_dataset_path(logger)
        cleaned_df = load_and_clean_dataset(csv_path, logger)
        insights = compute_dataset_insights(cleaned_df)

        autoviz_files, autoviz_sec = run_autoviz_eda(
            cleaned_df, AUTOVIZ_DIR, AUTOVIZ_INDEX_HTML, logger
        )
        sweetviz_sec = run_sweetviz_eda(cleaned_df, SWEETVIZ_HTML, logger)

        write_comparison_report(
            COMPARISON_MD, insights, autoviz_files, autoviz_sec, sweetviz_sec, logger
        )
        logger.info("W5D2 pipeline completed successfully.")
        return 0
    except Exception as exc:
        logger.error("W5D2 pipeline failed: %s", exc, exc_info=True)
        print(f"\n[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
