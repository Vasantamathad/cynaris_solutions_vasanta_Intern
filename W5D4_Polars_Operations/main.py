"""
W5D4: Polars: High-Performance DataFrame Operations

Generates a reproducible 100,000-row Indian E-Commerce orders CSV, executes 5
analytical operations across DuckDB (SQL), Pandas, Polars Eager, and Polars
Lazy (scan_csv + query optimizer), benchmarks speed, compares syntax, and
exports a 5-criteria comparison report.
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
DATA_FILE = BASE_DIR / "data" / "ecommerce_orders_100k.csv"
RESULTS_DIR = BASE_DIR / "results"
BENCHMARK_CSV = RESULTS_DIR / "benchmark_results.csv"
QUERY_OUTPUTS_TXT = RESULTS_DIR / "query_outputs.txt"
COMPARISON_REPORT_MD = RESULTS_DIR / "comparison_report.md"
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "polars_benchmark_log.txt"

NUM_ROWS = 100_000
RANDOM_SEED = 2026
BENCHMARK_REPEATS = 3


def configure_logging(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configure timestamped file and console logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("w5d4_polars")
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


def generate_100k_orders_csv(csv_path: Path, logger: logging.Logger, num_rows: int = NUM_ROWS) -> Path:
    """Generate a reproducible 100,000-row Indian e-commerce orders CSV."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if csv_path.exists() and csv_path.is_file():
        row_count = sum(1 for _ in csv_path.open("r", encoding="utf-8")) - 1
        if row_count == num_rows:
            logger.info("Reusing existing %d-row dataset at '%s'.", row_count, csv_path)
            return csv_path

    rng = np.random.default_rng(RANDOM_SEED)

    cities = np.array(["Bengaluru", "Mumbai", "Delhi NCR", "Hyderabad", "Pune", "Chennai", "Kolkata", "Jaipur"])
    city_probs = [0.26, 0.22, 0.18, 0.10, 0.08, 0.07, 0.05, 0.04]

    categories = np.array(["Electronics", "Fashion", "Home & Kitchen", "Beauty", "Grocery", "Books", "Fitness"])
    cat_probs = [0.24, 0.22, 0.16, 0.12, 0.12, 0.08, 0.06]

    payments = np.array(["UPI", "Credit Card", "Debit Card", "Cash on Delivery", "Net Banking", "Wallet"])
    pay_probs = [0.42, 0.20, 0.12, 0.14, 0.06, 0.06]

    sellers = np.array([f"Seller_{i:04d}" for i in range(1, 1501)])

    years = rng.integers(2020, 2026, size=num_rows)
    months = rng.integers(1, 13, size=num_rows)
    days = rng.integers(1, 29, size=num_rows)
    order_dates = [f"{y}-{m:02d}-{d:02d}" for y, m, d in zip(years, months, days)]

    amounts = np.round(np.exp(rng.normal(loc=7.4, scale=0.95, size=num_rows)), 2)
    quantities = rng.integers(1, 8, size=num_rows)
    discounts = rng.choice([0, 5, 10, 15, 20, 25], size=num_rows, p=[0.30, 0.20, 0.22, 0.13, 0.10, 0.05])

    df = pd.DataFrame(
        {
            "order_id": np.arange(1, num_rows + 1),
            "order_date": order_dates,
            "year": years,
            "city": rng.choice(cities, size=num_rows, p=city_probs),
            "category": rng.choice(categories, size=num_rows, p=cat_probs),
            "payment_method": rng.choice(payments, size=num_rows, p=pay_probs),
            "seller_id": rng.choice(sellers, size=num_rows),
            "order_amount_inr": amounts,
            "quantity": quantities,
            "discount_pct": discounts,
        }
    )
    df.to_csv(csv_path, index=False, encoding="utf-8")
    size_mb = csv_path.stat().st_size / (1024 * 1024)
    logger.info("Generated %d-row CSV at '%s' (%.2f MB).", num_rows, csv_path, size_mb)
    return csv_path


def time_operation(fn: Callable[[], Any], repeats: int = BENCHMARK_REPEATS) -> tuple[Any, float]:
    """Run `fn` `repeats` times and return (last_result, avg_milliseconds)."""
    timings_ms: list[float] = []
    result: Any = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        result = fn()
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    return result, round(float(np.mean(timings_ms)), 3)


def run_pandas_benchmark(csv_path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """Run load + 5 analytical operations in Pandas."""
    timings: dict[str, float] = {}
    outputs: dict[str, str] = {}

    df, timings["Load CSV"] = time_operation(lambda: pd.read_csv(csv_path))

    def q1() -> pd.DataFrame:
        return (
            df.groupby("category", as_index=False)
            .agg(
                orders=("order_id", "count"),
                total_revenue_inr=("order_amount_inr", "sum"),
                avg_order_inr=("order_amount_inr", "mean"),
            )
            .sort_values("total_revenue_inr", ascending=False)
        )

    def q2() -> pd.DataFrame:
        sub = df[(df["year"] >= 2023) & (df["order_amount_inr"] >= 2000)]
        return (
            sub.groupby("city", as_index=False)
            .agg(
                high_value_orders=("order_id", "count"),
                total_revenue_inr=("order_amount_inr", "sum"),
            )
            .sort_values("total_revenue_inr", ascending=False)
        )

    def q3() -> pd.DataFrame:
        return (
            df.groupby("seller_id", as_index=False)
            .agg(
                orders=("order_id", "count"),
                total_revenue_inr=("order_amount_inr", "sum"),
            )
            .sort_values("total_revenue_inr", ascending=False)
            .head(10)
        )

    def q4() -> pd.DataFrame:
        return (
            df.groupby(["year", "payment_method"], as_index=False)
            .agg(
                orders=("order_id", "count"),
                avg_order_inr=("order_amount_inr", "mean"),
                max_order_inr=("order_amount_inr", "max"),
            )
            .sort_values(["year", "orders"], ascending=[True, False])
            .head(12)
        )

    def q5() -> pd.DataFrame:
        sub = df[df["quantity"] > 0].copy()
        sub["net_revenue_inr"] = sub["order_amount_inr"] * (1.0 - sub["discount_pct"] / 100.0)
        sub["rev_per_unit"] = sub["net_revenue_inr"] / sub["quantity"]
        return (
            sub.groupby("category", as_index=False)
            .agg(
                avg_net_revenue_inr=("net_revenue_inr", "mean"),
                avg_rev_per_unit=("rev_per_unit", "mean"),
            )
            .sort_values("avg_net_revenue_inr", ascending=False)
            .head(5)
        )

    for key, fn in (
        ("Q1: Category Revenue Summary", q1),
        ("Q2: Filtered City Revenue", q2),
        ("Q3: Top 10 Sellers", q3),
        ("Q4: Year x Payment Method", q4),
        ("Q5: Net Revenue & Unit Economics", q5),
    ):
        res, timings[key] = time_operation(fn)
        outputs[key] = res.to_string(index=False)

    return timings, outputs


def run_duckdb_benchmark(csv_path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """Run CSV ingestion + 5 analytical SQL queries in DuckDB."""
    timings: dict[str, float] = {}
    outputs: dict[str, str] = {}
    csv_sql = csv_path.as_posix()

    con = duckdb.connect(database=":memory:")
    try:
        _, timings["Load CSV"] = time_operation(
            lambda: con.execute(
                f"CREATE OR REPLACE TABLE orders AS SELECT * FROM read_csv_auto('{csv_sql}');"
            )
        )

        queries = {
            "Q1: Category Revenue Summary": """
                SELECT
                    category,
                    COUNT(order_id) AS orders,
                    SUM(order_amount_inr) AS total_revenue_inr,
                    AVG(order_amount_inr) AS avg_order_inr
                FROM orders
                GROUP BY category
                ORDER BY total_revenue_inr DESC;
            """,
            "Q2: Filtered City Revenue": """
                SELECT
                    city,
                    COUNT(order_id) AS high_value_orders,
                    SUM(order_amount_inr) AS total_revenue_inr
                FROM orders
                WHERE year >= 2023 AND order_amount_inr >= 2000
                GROUP BY city
                ORDER BY total_revenue_inr DESC;
            """,
            "Q3: Top 10 Sellers": """
                SELECT
                    seller_id,
                    COUNT(order_id) AS orders,
                    SUM(order_amount_inr) AS total_revenue_inr
                FROM orders
                GROUP BY seller_id
                ORDER BY total_revenue_inr DESC
                LIMIT 10;
            """,
            "Q4: Year x Payment Method": """
                SELECT
                    year,
                    payment_method,
                    COUNT(order_id) AS orders,
                    AVG(order_amount_inr) AS avg_order_inr,
                    MAX(order_amount_inr) AS max_order_inr
                FROM orders
                GROUP BY year, payment_method
                ORDER BY year ASC, orders DESC
                LIMIT 12;
            """,
            "Q5: Net Revenue & Unit Economics": """
                SELECT
                    category,
                    AVG(order_amount_inr * (1.0 - discount_pct / 100.0)) AS avg_net_revenue_inr,
                    AVG((order_amount_inr * (1.0 - discount_pct / 100.0)) / quantity) AS avg_rev_per_unit
                FROM orders
                WHERE quantity > 0
                GROUP BY category
                ORDER BY avg_net_revenue_inr DESC
                LIMIT 5;
            """,
        }

        for key, sql in queries.items():
            res, timings[key] = time_operation(lambda q=sql: con.execute(q).fetchdf())
            outputs[key] = res.to_string(index=False)
    finally:
        con.close()

    return timings, outputs


def run_polars_eager_benchmark(csv_path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """Run CSV load + 5 analytical operations in Polars Eager mode."""
    timings: dict[str, float] = {}
    outputs: dict[str, str] = {}

    df, timings["Load CSV"] = time_operation(lambda: pl.read_csv(csv_path))

    def q1() -> pl.DataFrame:
        return (
            df.group_by("category")
            .agg(
                pl.len().alias("orders"),
                pl.col("order_amount_inr").sum().alias("total_revenue_inr"),
                pl.col("order_amount_inr").mean().alias("avg_order_inr"),
            )
            .sort("total_revenue_inr", descending=True)
        )

    def q2() -> pl.DataFrame:
        return (
            df.filter((pl.col("year") >= 2023) & (pl.col("order_amount_inr") >= 2000))
            .group_by("city")
            .agg(
                pl.len().alias("high_value_orders"),
                pl.col("order_amount_inr").sum().alias("total_revenue_inr"),
            )
            .sort("total_revenue_inr", descending=True)
        )

    def q3() -> pl.DataFrame:
        return (
            df.group_by("seller_id")
            .agg(
                pl.len().alias("orders"),
                pl.col("order_amount_inr").sum().alias("total_revenue_inr"),
            )
            .sort("total_revenue_inr", descending=True)
            .head(10)
        )

    def q4() -> pl.DataFrame:
        return (
            df.group_by(["year", "payment_method"])
            .agg(
                pl.len().alias("orders"),
                pl.col("order_amount_inr").mean().alias("avg_order_inr"),
                pl.col("order_amount_inr").max().alias("max_order_inr"),
            )
            .sort(["year", "orders"], descending=[False, True])
            .head(12)
        )

    def q5() -> pl.DataFrame:
        net_rev = pl.col("order_amount_inr") * (1.0 - pl.col("discount_pct") / 100.0)
        return (
            df.filter(pl.col("quantity") > 0)
            .with_columns(
                net_rev.alias("net_revenue_inr"),
                (net_rev / pl.col("quantity")).alias("rev_per_unit"),
            )
            .group_by("category")
            .agg(
                pl.col("net_revenue_inr").mean().alias("avg_net_revenue_inr"),
                pl.col("rev_per_unit").mean().alias("avg_rev_per_unit"),
            )
            .sort("avg_net_revenue_inr", descending=True)
            .head(5)
        )

    for key, fn in (
        ("Q1: Category Revenue Summary", q1),
        ("Q2: Filtered City Revenue", q2),
        ("Q3: Top 10 Sellers", q3),
        ("Q4: Year x Payment Method", q4),
        ("Q5: Net Revenue & Unit Economics", q5),
    ):
        res, timings[key] = time_operation(fn)
        outputs[key] = pd.DataFrame(res.to_dicts()).to_string(index=False)

    return timings, outputs


def run_polars_lazy_showcase(csv_path: Path) -> tuple[dict[str, float], str]:
    """Demonstrate Polars LazyFrame (scan_csv + predicate/projection pushdown)."""
    timings: dict[str, float] = {}
    lazy_q2 = (
        pl.scan_csv(csv_path)
        .filter((pl.col("year") >= 2023) & (pl.col("order_amount_inr") >= 2000))
        .group_by("city")
        .agg(
            pl.len().alias("high_value_orders"),
            pl.col("order_amount_inr").sum().alias("total_revenue_inr"),
        )
        .sort("total_revenue_inr", descending=True)
    )
    plan_text = lazy_q2.explain(optimized=True)
    _, timings["Lazy scan_csv Q2 (End-to-End)"] = time_operation(lambda: lazy_q2.collect())
    return timings, plan_text


def save_outputs_and_report(
    pandas_t: dict[str, float],
    duckdb_t: dict[str, float],
    polars_t: dict[str, float],
    lazy_t: dict[str, float],
    lazy_plan: str,
    pandas_out: dict[str, str],
    duckdb_out: dict[str, str],
    polars_out: dict[str, str],
    logger: logging.Logger,
) -> None:
    """Save benchmark CSV, full query outputs TXT, and 5-criteria comparison report."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    rows = []
    for op in pandas_t:
        p_ms, d_ms, l_ms = pandas_t[op], duckdb_t[op], polars_t[op]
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
    bench_df = pd.concat([pd.DataFrame(rows), pd.DataFrame([total_row])], ignore_index=True)
    bench_df.to_csv(BENCHMARK_CSV, index=False, encoding="utf-8")
    logger.info("Saved benchmark CSV to '%s'.", BENCHMARK_CSV)

    out_lines = [
        f"W5D4 Analytical Query Outputs ({NUM_ROWS:,}-Row E-Commerce Orders CSV)",
        f"Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 78,
        "",
    ]
    for q_name in pandas_out:
        out_lines.extend(
            [
                f"### {q_name}",
                f"[Polars Eager ({polars_t[q_name]} ms)]",
                polars_out[q_name],
                "",
                f"[DuckDB ({duckdb_t[q_name]} ms)]",
                duckdb_out[q_name],
                "",
                f"[Pandas ({pandas_t[q_name]} ms)]",
                pandas_out[q_name],
                "-" * 78,
            ]
        )
    out_lines.extend(
        [
            f"### Polars Lazy API Showcase (scan_csv -> optimized query plan)",
            f"End-to-End Execution Time: {lazy_t['Lazy scan_csv Q2 (End-to-End)']} ms",
            lazy_plan,
        ]
    )
    QUERY_OUTPUTS_TXT.write_text("\n".join(out_lines), encoding="utf-8")
    logger.info("Saved query outputs & lazy plan to '%s'.", QUERY_OUTPUTS_TXT)

    bench_md = bench_df.to_markdown(index=False)
    lazy_q2_ms = lazy_t["Lazy scan_csv Q2 (End-to-End)"]

    report_md = "\n".join(
        [
            "# W5D4: Polars, DuckDB & Pandas — High-Performance Benchmark & Comparison Report",
            "",
            f"*Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Dataset: `{NUM_ROWS:,}` rows (`data/ecommerce_orders_100k.csv`) | Averaged over `{BENCHMARK_REPEATS}` runs*",
            "",
            "## 1. Benchmark Results (100,000 Rows)",
            "",
            bench_md,
            "",
            f"- **Polars Lazy End-to-End (`pl.scan_csv` + filter + group_by + sort `.collect()`):** `{lazy_q2_ms} ms` (automatically applies projection and predicate pushdown before reading the CSV).",
            "",
            "## 2. Pandas vs DuckDB vs Polars — 5-Criteria Comparison Table",
            "",
            "| Criteria | Pandas | DuckDB | Polars |",
            "|---|---|---|---|",
            f"| **1. Execution Speed (100k Rows)** | `{total_row['Pandas (ms)']} ms` total; single-threaded Python/NumPy execution. | `{total_row['DuckDB (ms)']} ms` total; fast vectorized C++ SQL engine on aggregations. | `{total_row['Polars (ms)']} ms` total (and `{lazy_q2_ms} ms` lazy scan+Q2); multi-threaded Rust engine. |",
            "| **2. Memory & Lazy / Out-of-Core Execution** | Eager and in-memory only; copies intermediate slices and struggles near RAM limits. | Streaming & out-of-core execution; queries Parquet/CSV larger than RAM directly from disk. | Apache Arrow zero-copy memory + `scan_csv()` lazy query optimizer (`projection` & `predicate` pushdown) + streaming. |",
            "| **3. Syntax & Learning Curve** | Imperative indexing/chaining (`df[cond].groupby(...)`); familiar but verbose for multi-column expressions. | Standard SQL (`SELECT ... FROM read_csv_auto(...) WHERE ... GROUP BY ...`); zero learning curve for SQL users. | Declarative expression API (`pl.col()`, `.with_columns()`, `.group_by().agg()`); clean, composable, no index confusion. |",
            "| **4. Ecosystem & Integration** | Universal standard across `scikit-learn`, `Matplotlib`, `Seaborn`, and notebooks. | Native `.fetchdf()`, `.pl()`, Arrow, Parquet, and BI/SQL pipeline integration. | First-class Apache Arrow support; converts to Pandas/NumPy easily via `.to_pandas()` / `.to_numpy()`. |",
            "| **5. Best Use Cases** | Exploratory notebooks (<1M rows), quick prototyping, `scikit-learn` ML pipelines. | Ad-hoc SQL analytics over large CSV/Parquet files, multi-table joins, local analytical warehouse. | High-throughput DataFrame ETL (1M–100M+ rows), multi-core feature engineering, lazy pipelines. |",
            "",
            "## 3. Syntax Comparison (Query 5: Net Revenue & Unit Economics)",
            "",
            "**Polars (Expressions):**",
            "```python",
            "net_rev = pl.col('order_amount_inr') * (1.0 - pl.col('discount_pct') / 100.0)",
            "df.filter(pl.col('quantity') > 0)",
            "  .with_columns(net_rev.alias('net_revenue_inr'), (net_rev / pl.col('quantity')).alias('rev_per_unit'))",
            "  .group_by('category')",
            "  .agg(pl.col('net_revenue_inr').mean().alias('avg_net_revenue_inr'), pl.col('rev_per_unit').mean().alias('avg_rev_per_unit'))",
            "  .sort('avg_net_revenue_inr', descending=True)",
            "  .head(5)",
            "```",
            "",
            "**DuckDB (SQL):**",
            "```sql",
            "SELECT category,",
            "       AVG(order_amount_inr * (1.0 - discount_pct / 100.0)) AS avg_net_revenue_inr,",
            "       AVG((order_amount_inr * (1.0 - discount_pct / 100.0)) / quantity) AS avg_rev_per_unit",
            "FROM orders WHERE quantity > 0",
            "GROUP BY category ORDER BY avg_net_revenue_inr DESC LIMIT 5;",
            "```",
            "",
            "**Pandas:**",
            "```python",
            "sub = df[df['quantity'] > 0].copy()",
            "sub['net_revenue_inr'] = sub['order_amount_inr'] * (1.0 - sub['discount_pct'] / 100.0)",
            "sub['rev_per_unit'] = sub['net_revenue_inr'] / sub['quantity']",
            "sub.groupby('category', as_index=False).agg(avg_net_revenue_inr=('net_revenue_inr', 'mean'), avg_rev_per_unit=('rev_per_unit', 'mean')).sort_values('avg_net_revenue_inr', ascending=False).head(5)",
            "```",
            "",
        ]
    )
    COMPARISON_REPORT_MD.write_text(report_md, encoding="utf-8")
    logger.info("Saved comparison report to '%s'.", COMPARISON_REPORT_MD)

    print("\n" + "=" * 78)
    print("W5D4 BENCHMARK SUMMARY (Averaged over 3 runs, milliseconds)")
    print("=" * 78)
    print(bench_df.to_string(index=False))
    print(f"Polars Lazy scan_csv Q2 End-to-End: {lazy_q2_ms} ms")
    print("=" * 78 + "\n")


def main() -> int:
    """Run the complete W5D4 Polars, DuckDB, and Pandas benchmark suite."""
    logger = configure_logging(LOG_FILE)
    logger.info("Starting W5D4 Polars High-Performance DataFrame benchmark.")

    try:
        csv_path = generate_100k_orders_csv(DATA_FILE, logger, NUM_ROWS)

        logger.info("Running Pandas benchmark...")
        pandas_t, pandas_out = run_pandas_benchmark(csv_path)

        logger.info("Running DuckDB SQL benchmark...")
        duckdb_t, duckdb_out = run_duckdb_benchmark(csv_path)

        logger.info("Running Polars Eager & Lazy benchmarks...")
        polars_t, polars_out = run_polars_eager_benchmark(csv_path)
        lazy_t, lazy_plan = run_polars_lazy_showcase(csv_path)

        save_outputs_and_report(
            pandas_t, duckdb_t, polars_t, lazy_t, lazy_plan,
            pandas_out, duckdb_out, polars_out, logger,
        )
        logger.info("W5D4 benchmark completed successfully.")
        return 0
    except Exception as exc:
        logger.error("W5D4 benchmark failed: %s", exc, exc_info=True)
        print(f"\n[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
