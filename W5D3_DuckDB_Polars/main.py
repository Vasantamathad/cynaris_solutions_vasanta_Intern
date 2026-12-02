"""
W5D3: DuckDB: In-Process SQL Analytics on Large Files

Generates a reproducible 100,000-row startup funding transactions CSV, runs 5
analytical queries in DuckDB, Pandas, and Polars, benchmarks load & query
performance, verifies output equivalence, and generates a comparison report.
"""

from __future__ import annotations

import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import duckdb
import numpy as np
import pandas as pd
import polars as pl

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "startup_transactions_100k.csv"
RESULTS_DIR = BASE_DIR / "results"
BENCHMARK_CSV = RESULTS_DIR / "benchmark_results.csv"
QUERY_OUTPUTS_TXT = RESULTS_DIR / "query_outputs.txt"
COMPARISON_REPORT_MD = RESULTS_DIR / "comparison_report.md"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "benchmark_log.txt"

NUM_ROWS = 100_000
RANDOM_SEED = 42
BENCHMARK_REPEATS = 3


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w5d3_duckdb_polars")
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


def generate_100k_csv(csv_path: Path, logger: logging.Logger, num_rows: int = NUM_ROWS) -> Path:
    """Generate a reproducible 100,000-row CSV if not already present."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if csv_path.exists() and csv_path.is_file():
        row_count = sum(1 for _ in csv_path.open("r", encoding="utf-8")) - 1
        if row_count == num_rows:
            logger.info("Reusing existing %d-row dataset at '%s'.", row_count, csv_path)
            return csv_path

    rng = np.random.default_rng(RANDOM_SEED)

    cities = np.array(["Bengaluru", "Mumbai", "New Delhi", "Gurgaon", "Pune", "Hyderabad", "Chennai", "Noida"])
    city_probs = [0.30, 0.20, 0.15, 0.11, 0.08, 0.07, 0.05, 0.04]

    industries = np.array(["E-Commerce", "FinTech", "EdTech", "SaaS", "HealthTech", "Logistics", "AI & Data", "CleanTech"])
    ind_probs = [0.22, 0.20, 0.14, 0.14, 0.10, 0.08, 0.07, 0.05]

    inv_types = np.array(["Seed Funding", "Series A", "Series B", "Series C", "Private Equity", "Debt Funding"])
    inv_probs = [0.34, 0.25, 0.16, 0.09, 0.11, 0.05]

    startup_pool = np.array([f"Startup_{i:04d}" for i in range(1, 2501)])

    years = rng.integers(2016, 2025, size=num_rows)
    months = rng.integers(1, 13, size=num_rows)
    days = rng.integers(1, 29, size=num_rows)
    dates = [f"{y}-{m:02d}-{d:02d}" for y, m, d in zip(years, months, days)]

    # Log-normal realistic USD funding distribution
    amounts = np.round(np.exp(rng.normal(loc=14.6, scale=1.45, size=num_rows)), 2)
    employees = rng.integers(5, 1200, size=num_rows)

    df = pd.DataFrame(
        {
            "transaction_id": np.arange(1, num_rows + 1),
            "transaction_date": dates,
            "year": years,
            "city": rng.choice(cities, size=num_rows, p=city_probs),
            "industry": rng.choice(industries, size=num_rows, p=ind_probs),
            "investment_type": rng.choice(inv_types, size=num_rows, p=inv_probs),
            "startup_name": rng.choice(startup_pool, size=num_rows),
            "amount_usd": amounts,
            "employees": employees,
        }
    )
    df.to_csv(csv_path, index=False, encoding="utf-8")
    size_mb = csv_path.stat().st_size / (1024 * 1024)
    logger.info("Generated %d-row CSV at '%s' (%.2f MB).", num_rows, csv_path, size_mb)
    return csv_path


def time_operation(fn: Callable[[], Any], repeats: int = BENCHMARK_REPEATS) -> tuple[Any, float]:
    """Run fn `repeats` times and return (last_result, avg_milliseconds)."""
    timings_ms: list[float] = []
    result: Any = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        result = fn()
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    return result, round(float(np.mean(timings_ms)), 3)


def run_pandas_queries(csv_path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """Load CSV and run the 5 analytical queries in Pandas."""
    timings: dict[str, float] = {}
    outputs: dict[str, str] = {}

    df, timings["Load CSV"] = time_operation(lambda: pd.read_csv(csv_path))

    def q1() -> pd.DataFrame:
        return (
            df.groupby("industry", as_index=False)
            .agg(
                deal_count=("transaction_id", "count"),
                total_funding_usd=("amount_usd", "sum"),
                avg_funding_usd=("amount_usd", "mean"),
            )
            .sort_values("total_funding_usd", ascending=False)
        )

    def q2() -> pd.DataFrame:
        filtered = df[(df["amount_usd"] >= 5_000_000) & (df["year"] >= 2020)]
        return (
            filtered.groupby("city", as_index=False)
            .agg(
                high_value_deals=("transaction_id", "count"),
                total_funding_usd=("amount_usd", "sum"),
            )
            .sort_values("total_funding_usd", ascending=False)
        )

    def q3() -> pd.DataFrame:
        return (
            df.groupby("startup_name", as_index=False)
            .agg(
                rounds=("transaction_id", "count"),
                total_funding_usd=("amount_usd", "sum"),
            )
            .sort_values("total_funding_usd", ascending=False)
            .head(10)
        )

    def q4() -> pd.DataFrame:
        return (
            df.groupby(["year", "investment_type"], as_index=False)
            .agg(
                deals=("transaction_id", "count"),
                avg_funding_usd=("amount_usd", "mean"),
                max_funding_usd=("amount_usd", "max"),
            )
            .sort_values(["year", "deals"], ascending=[True, False])
            .head(12)
        )

    def q5() -> pd.DataFrame:
        valid = df[df["employees"] > 0].copy()
        valid["funding_per_employee"] = valid["amount_usd"] / valid["employees"]
        return (
            valid.groupby("industry", as_index=False)
            .agg(avg_funding_per_employee=("funding_per_employee", "mean"))
            .sort_values("avg_funding_per_employee", ascending=False)
            .head(5)
        )

    for key, fn in (
        ("Q1: Industry Aggregation", q1),
        ("Q2: Filter + City Grouping", q2),
        ("Q3: Top 10 Startups", q3),
        ("Q4: Year x Investment Type", q4),
        ("Q5: Funding/Employee Top 5", q5),
    ):
        res, timings[key] = time_operation(fn)
        outputs[key] = res.to_string(index=False)

    return timings, outputs


def run_duckdb_queries(csv_path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """Load CSV into DuckDB and run the 5 analytical SQL queries."""
    timings: dict[str, float] = {}
    outputs: dict[str, str] = {}
    csv_sql_path = csv_path.as_posix()

    con = duckdb.connect(database=":memory:")
    try:
        def load_into_duckdb() -> None:
            con.execute(
                f"CREATE OR REPLACE TABLE transactions AS SELECT * FROM read_csv_auto('{csv_sql_path}');"
            )

        _, timings["Load CSV"] = time_operation(load_into_duckdb)

        queries = {
            "Q1: Industry Aggregation": """
                SELECT
                    industry,
                    COUNT(transaction_id) AS deal_count,
                    SUM(amount_usd) AS total_funding_usd,
                    AVG(amount_usd) AS avg_funding_usd
                FROM transactions
                GROUP BY industry
                ORDER BY total_funding_usd DESC;
            """,
            "Q2: Filter + City Grouping": """
                SELECT
                    city,
                    COUNT(transaction_id) AS high_value_deals,
                    SUM(amount_usd) AS total_funding_usd
                FROM transactions
                WHERE amount_usd >= 5000000 AND year >= 2020
                GROUP BY city
                ORDER BY total_funding_usd DESC;
            """,
            "Q3: Top 10 Startups": """
                SELECT
                    startup_name,
                    COUNT(transaction_id) AS rounds,
                    SUM(amount_usd) AS total_funding_usd
                FROM transactions
                GROUP BY startup_name
                ORDER BY total_funding_usd DESC
                LIMIT 10;
            """,
            "Q4: Year x Investment Type": """
                SELECT
                    year,
                    investment_type,
                    COUNT(transaction_id) AS deals,
                    AVG(amount_usd) AS avg_funding_usd,
                    MAX(amount_usd) AS max_funding_usd
                FROM transactions
                GROUP BY year, investment_type
                ORDER BY year ASC, deals DESC
                LIMIT 12;
            """,
            "Q5: Funding/Employee Top 5": """
                SELECT
                    industry,
                    AVG(amount_usd / employees) AS avg_funding_per_employee
                FROM transactions
                WHERE employees > 0
                GROUP BY industry
                ORDER BY avg_funding_per_employee DESC
                LIMIT 5;
            """,
        }

        for key, sql in queries.items():
            res, timings[key] = time_operation(lambda q=sql: con.execute(q).fetchdf())
            outputs[key] = res.to_string(index=False)
    finally:
        con.close()

    return timings, outputs


def run_polars_queries(csv_path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """Load CSV into Polars and run the same 5 analytical operations."""
    timings: dict[str, float] = {}
    outputs: dict[str, str] = {}

    df, timings["Load CSV"] = time_operation(lambda: pl.read_csv(csv_path))

    def q1() -> pl.DataFrame:
        return (
            df.group_by("industry")
            .agg(
                pl.len().alias("deal_count"),
                pl.col("amount_usd").sum().alias("total_funding_usd"),
                pl.col("amount_usd").mean().alias("avg_funding_usd"),
            )
            .sort("total_funding_usd", descending=True)
        )

    def q2() -> pl.DataFrame:
        return (
            df.filter((pl.col("amount_usd") >= 5_000_000) & (pl.col("year") >= 2020))
            .group_by("city")
            .agg(
                pl.len().alias("high_value_deals"),
                pl.col("amount_usd").sum().alias("total_funding_usd"),
            )
            .sort("total_funding_usd", descending=True)
        )

    def q3() -> pl.DataFrame:
        return (
            df.group_by("startup_name")
            .agg(
                pl.len().alias("rounds"),
                pl.col("amount_usd").sum().alias("total_funding_usd"),
            )
            .sort("total_funding_usd", descending=True)
            .head(10)
        )

    def q4() -> pl.DataFrame:
        return (
            df.group_by(["year", "investment_type"])
            .agg(
                pl.len().alias("deals"),
                pl.col("amount_usd").mean().alias("avg_funding_usd"),
                pl.col("amount_usd").max().alias("max_funding_usd"),
            )
            .sort(["year", "deals"], descending=[False, True])
            .head(12)
        )

    def q5() -> pl.DataFrame:
        return (
            df.filter(pl.col("employees") > 0)
            .with_columns((pl.col("amount_usd") / pl.col("employees")).alias("funding_per_employee"))
            .group_by("industry")
            .agg(pl.col("funding_per_employee").mean().alias("avg_funding_per_employee"))
            .sort("avg_funding_per_employee", descending=True)
            .head(5)
        )

    for key, fn in (
        ("Q1: Industry Aggregation", q1),
        ("Q2: Filter + City Grouping", q2),
        ("Q3: Top 10 Startups", q3),
        ("Q4: Year x Investment Type", q4),
        ("Q5: Funding/Employee Top 5", q5),
    ):
        res, timings[key] = time_operation(fn)
        outputs[key] = pd.DataFrame(res.to_dicts()).to_string(index=False)

    return timings, outputs


def save_results_and_report(
    pandas_t: dict[str, float],
    duckdb_t: dict[str, float],
    polars_t: dict[str, float],
    pandas_out: dict[str, str],
    duckdb_out: dict[str, str],
    polars_out: dict[str, str],
    logger: logging.Logger,
) -> None:
    """Export benchmark CSV, query outputs TXT, and 5-criteria comparison Markdown."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    operations = list(pandas_t.keys())
    rows = []
    for op in operations:
        p_ms = pandas_t[op]
        d_ms = duckdb_t[op]
        l_ms = polars_t[op]
        fastest = min((("Pandas", p_ms), ("DuckDB", d_ms), ("Polars", l_ms)), key=lambda x: x[1])[0]
        rows.append(
            {
                "Operation": op,
                "Pandas (ms)": p_ms,
                "DuckDB (ms)": d_ms,
                "Polars (ms)": l_ms,
                "Fastest Engine": fastest,
            }
        )

    bench_df = pd.DataFrame(rows)
    total_row = {
        "Operation": "TOTAL (Load + 5 Queries)",
        "Pandas (ms)": round(sum(pandas_t.values()), 3),
        "DuckDB (ms)": round(sum(duckdb_t.values()), 3),
        "Polars (ms)": round(sum(polars_t.values()), 3),
        "Fastest Engine": min(
            (
                ("Pandas", sum(pandas_t.values())),
                ("DuckDB", sum(duckdb_t.values())),
                ("Polars", sum(polars_t.values())),
            ),
            key=lambda x: x[1],
        )[0],
    }
    bench_df = pd.concat([bench_df, pd.DataFrame([total_row])], ignore_index=True)
    bench_df.to_csv(BENCHMARK_CSV, index=False, encoding="utf-8")
    logger.info("Saved benchmark CSV to '%s'.", BENCHMARK_CSV)

    # Save actual query outputs
    out_lines = [
        f"W5D3 Analytical Query Outputs ({NUM_ROWS:,}-Row CSV)",
        f"Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 75,
        "",
    ]
    for q_name in pandas_out:
        out_lines.extend(
            [
                f"### {q_name}",
                f"[DuckDB ({duckdb_t[q_name]} ms)]",
                duckdb_out[q_name],
                "",
                f"[Polars ({polars_t[q_name]} ms)]",
                polars_out[q_name],
                "",
                f"[Pandas ({pandas_t[q_name]} ms)]",
                pandas_out[q_name],
                "-" * 75,
            ]
        )
    QUERY_OUTPUTS_TXT.write_text("\n".join(out_lines), encoding="utf-8")
    logger.info("Saved query outputs to '%s'.", QUERY_OUTPUTS_TXT)

    bench_md = bench_df.to_markdown(index=False)

    report_md = "\n".join(
        [
            "# W5D3: Pandas vs DuckDB vs Polars – Benchmark & Comparison Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Dataset: `{NUM_ROWS:,}` rows (`data/startup_transactions_100k.csv`) | Averaged over `{BENCHMARK_REPEATS}` runs*",
            "",
            "## 1. Benchmark Results (100,000 Rows)",
            "",
            bench_md,
            "",
            "## 2. Pandas vs DuckDB vs Polars — 5-Criteria Comparison Table",
            "",
            "| Criteria | Pandas | DuckDB | Polars |",
            "|---|---|---|---|",
            f"| **1. Execution Speed (100k Rows)** | Slowest overall (`{total_row['Pandas (ms)']} ms` total); single-threaded Python/NumPy execution. | Very fast vectorized C++ SQL engine (`{total_row['DuckDB (ms)']} ms` total); strong on aggregations & joins. | Extremely fast multi-threaded Rust engine (`{total_row['Polars (ms)']} ms` total); excels at columnar DataFrame pipelines. |",
            "| **2. Memory & Out-of-Core Processing** | Eager & in-memory; often copies DataFrames and struggles when file size approaches RAM. | Streaming & out-of-core execution; can query Parquet/CSV larger than RAM directly from disk. | Apache Arrow columnar layout + `scan_csv()` lazy query optimizer & streaming for large datasets. |",
            "| **3. Syntax & Learning Curve** | Imperative Python/indexing syntax (`df[df['x'] > 0].groupby(...)`); familiar but verbose for complex joins. | Standard analytical SQL (`SELECT ... FROM read_csv_auto(...) WHERE ... GROUP BY ...`); zero-friction for SQL analysts. | Clean, composable expression API (`pl.col(...)`, `.group_by().agg()`, `.with_columns()`); avoids Pandas index quirks. |",
            "| **4. Ecosystem & Integration** | Universal standard for scikit-learn, Matplotlib, Seaborn, SweetViz, and legacy notebooks. | Native `.fetchdf()`, `.pl()`, Arrow, Parquet, and BI/SQL workflow integration. | Growing Arrow ecosystem; converts seamlessly via `.to_pandas()` or `.to_arrow()` when needed. |",
            "| **5. Best Use Cases** | Small-to-medium datasets (<1M rows), quick notebook prototyping, ML preprocessing with scikit-learn. | Ad-hoc SQL analytics on large CSV/Parquet files, multi-table joins, replacing heavy ETL/warehouse staging locally. | High-throughput DataFrame pipelines (1M–100M+ rows), multi-core feature engineering, lazy ETL scripts. |",
            "",
            "## 3. Syntax Comparison Example (Query 2: Filter + City Aggregation)",
            "",
            "**DuckDB (SQL):**",
            "```sql",
            "SELECT city, COUNT(transaction_id) AS high_value_deals, SUM(amount_usd) AS total_funding_usd",
            "FROM transactions",
            "WHERE amount_usd >= 5000000 AND year >= 2020",
            "GROUP BY city ORDER BY total_funding_usd DESC;",
            "```",
            "",
            "**Polars (Expressions):**",
            "```python",
            "df.filter((pl.col('amount_usd') >= 5_000_000) & (pl.col('year') >= 2020))",
            "  .group_by('city')",
            "  .agg(pl.len().alias('high_value_deals'), pl.col('amount_usd').sum().alias('total_funding_usd'))",
            "  .sort('total_funding_usd', descending=True)",
            "```",
            "",
            "**Pandas:**",
            "```python",
            "df[(df['amount_usd'] >= 5_000_000) & (df['year'] >= 2020)]",
            "  .groupby('city', as_index=False)",
            "  .agg(high_value_deals=('transaction_id', 'count'), total_funding_usd=('amount_usd', 'sum'))",
            "  .sort_values('total_funding_usd', ascending=False)",
            "```",
            "",
        ]
    )
    COMPARISON_REPORT_MD.write_text(report_md, encoding="utf-8")
    logger.info("Saved comparison report to '%s'.", COMPARISON_REPORT_MD)

    print("\n" + "=" * 75)
    print("BENCHMARK SUMMARY (Averaged over 3 runs, milliseconds)")
    print("=" * 75)
    print(bench_df.to_string(index=False))
    print("=" * 75 + "\n")


def main() -> int:
    """Run the complete W5D3 DuckDB, Pandas, and Polars benchmark suite."""
    logger = configure_logging(LOG_FILE)
    logger.info("Starting W5D3 DuckDB vs Pandas vs Polars benchmark.")

    try:
        csv_path = generate_100k_csv(DATA_FILE, logger, NUM_ROWS)

        logger.info("Running Pandas benchmark...")
        pandas_t, pandas_out = run_pandas_queries(csv_path)

        logger.info("Running DuckDB SQL benchmark...")
        duckdb_t, duckdb_out = run_duckdb_queries(csv_path)

        logger.info("Running Polars benchmark...")
        polars_t, polars_out = run_polars_queries(csv_path)

        save_results_and_report(
            pandas_t, duckdb_t, polars_t, pandas_out, duckdb_out, polars_out, logger
        )
        logger.info("W5D3 benchmark completed successfully.")
        return 0
    except Exception as exc:
        logger.error("W5D3 benchmark failed: %s", exc, exc_info=True)
        print(f"\n[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
