W5D3: Pandas vs DuckDB vs Polars – Benchmark & Comparison Report

Generated At: 2026-12-01 20:31:34 | Dataset: `100,000` rows (`data/startup_transactions_100k.csv`) | Averaged over `3` runs

1. Benchmark Results (100,000 Rows)

| Operation                  |   Pandas (ms) |   DuckDB (ms) |   Polars (ms) | Fastest Engine   |
|:---------------------------|--------------:|--------------:|--------------:|:-----------------|
| Load CSV                   |        85.251 |       120.843 |        22.342 | Polars           |
| Q1: Industry Aggregation   |         7.715 |         5.903 |         4.972 | Polars           |
| Q2: Filter + City Grouping |         4.79  |         4.109 |         3.547 | Polars           |
| Q3: Top 10 Startups        |         7.767 |         7.521 |         6.712 | Polars           |
| Q4: Year x Investment Type |         8.577 |         9.128 |         7.504 | Polars           |
| Q5: Funding/Employee Top 5 |        14.374 |         5.671 |         4.944 | Polars           |
| TOTAL (Load + 5 Queries)   |       128.474 |       153.175 |        50.021 | Polars           |

2. Pandas vs DuckDB vs Polars — 5-Criteria Comparison Table

| Criteria | Pandas | DuckDB | Polars |
|---|---|---|---|
| 1. Execution Speed (100k Rows)| Slowest overall (`128.474 ms` total); single-threaded Python/NumPy execution. | Very fast vectorized C++ SQL engine (`153.175 ms` total); strong on aggregations & joins. | Extremely fast multi-threaded Rust engine (`50.021 ms` total); excels at columnar DataFrame pipelines. |
| 2. Memory & Out-of-Core Processing | Eager & in-memory; often copies DataFrames and struggles when file size approaches RAM. | Streaming & out-of-core execution; can query Parquet/CSV larger than RAM directly from disk. | Apache Arrow columnar layout + `scan_csv()` lazy query optimizer & streaming for large datasets. |
| 3. Syntax & Learning Curve | Imperative Python/indexing syntax (`df[df['x'] > 0].groupby(...)`); familiar but verbose for complex joins. | Standard analytical SQL (`SELECT ... FROM read_csv_auto(...) WHERE ... GROUP BY ...`); zero-friction for SQL analysts. | Clean, composable expression API (`pl.col(...)`, `.group_by().agg()`, `.with_columns()`); avoids Pandas index quirks. |
| 4. Ecosystem & Integration | Universal standard for scikit-learn, Matplotlib, Seaborn, SweetViz, and legacy notebooks. | Native `.fetchdf()`, `.pl()`, Arrow, Parquet, and BI/SQL workflow integration. | Growing Arrow ecosystem; converts seamlessly via `.to_pandas()` or `.to_arrow()` when needed. |
| 5. Best Use Cases | Small-to-medium datasets (<1M rows), quick notebook prototyping, ML preprocessing with scikit-learn. | Ad-hoc SQL analytics on large CSV/Parquet files, multi-table joins, replacing heavy ETL/warehouse staging locally. | High-throughput DataFrame pipelines (1M–100M+ rows), multi-core feature engineering, lazy ETL scripts. |

3. Syntax Comparison Example (Query 2: Filter + City Aggregation)

DuckDB (SQL):
sql
SELECT city, COUNT(transaction_id) AS high_value_deals, SUM(amount_usd) AS total_funding_usd
FROM transactions
WHERE amount_usd >= 5000000 AND year >= 2020
GROUP BY city ORDER BY total_funding_usd DESC;


Polars (Expressions):
python
df.filter((pl.col('amount_usd') >= 5_000_000) & (pl.col('year') >= 2020))
  .group_by('city')
  .agg(pl.len().alias('high_value_deals'), pl.col('amount_usd').sum().alias('total_funding_usd'))
  .sort('total_funding_usd', descending=True)

Pandas:
python
df[(df['amount_usd'] >= 5_000_000) & (df['year'] >= 2020)]
  .groupby('city', as_index=False)
  .agg(high_value_deals=('transaction_id', 'count'), total_funding_usd=('amount_usd', 'sum'))
  .sort_values('total_funding_usd', ascending=False)

