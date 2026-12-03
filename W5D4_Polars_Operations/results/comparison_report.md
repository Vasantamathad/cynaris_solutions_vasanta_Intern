# W5D4: Polars, DuckDB & Pandas — High-Performance Benchmark & Comparison Report

*Generated At: 2026-12-02 22:07:30 | Dataset: `100,000` rows (`data/ecommerce_orders_100k.csv`) | Averaged over `3` runs*

## 1. Benchmark Results (100,000 Rows)

| Operation                        |   Pandas (ms) |   DuckDB (ms) |   Polars (ms) | Fastest Engine   |
|:---------------------------------|--------------:|--------------:|--------------:|:-----------------|
| Load CSV                         |        99.899 |       164.718 |        26.773 | Polars           |
| Q1: Category Revenue Summary     |        11.406 |        10.171 |         7.059 | Polars           |
| Q2: Filtered City Revenue        |         8.905 |         6.781 |         6.388 | Polars           |
| Q3: Top 10 Sellers               |         7.099 |         9.125 |        11.543 | Pandas           |
| Q4: Year x Payment Method        |         9.941 |        10.026 |        11.948 | Pandas           |
| Q5: Net Revenue & Unit Economics |        35.569 |         7.946 |        11.457 | DuckDB           |
| TOTAL (Load + 5 Queries)         |       172.819 |       208.767 |        75.168 | Polars           |

- **Polars Lazy End-to-End (`pl.scan_csv` + filter + group_by + sort `.collect()`):** `15.737 ms` (automatically applies projection and predicate pushdown before reading the CSV).

## 2. Pandas vs DuckDB vs Polars — 5-Criteria Comparison Table

| Criteria | Pandas | DuckDB | Polars |
|---|---|---|---|
| **1. Execution Speed (100k Rows)** | `172.819 ms` total; single-threaded Python/NumPy execution. | `208.767 ms` total; fast vectorized C++ SQL engine on aggregations. | `75.168 ms` total (and `15.737 ms` lazy scan+Q2); multi-threaded Rust engine. |
| **2. Memory & Lazy / Out-of-Core Execution** | Eager and in-memory only; copies intermediate slices and struggles near RAM limits. | Streaming & out-of-core execution; queries Parquet/CSV larger than RAM directly from disk. | Apache Arrow zero-copy memory + `scan_csv()` lazy query optimizer (`projection` & `predicate` pushdown) + streaming. |
| **3. Syntax & Learning Curve** | Imperative indexing/chaining (`df[cond].groupby(...)`); familiar but verbose for multi-column expressions. | Standard SQL (`SELECT ... FROM read_csv_auto(...) WHERE ... GROUP BY ...`); zero learning curve for SQL users. | Declarative expression API (`pl.col()`, `.with_columns()`, `.group_by().agg()`); clean, composable, no index confusion. |
| **4. Ecosystem & Integration** | Universal standard across `scikit-learn`, `Matplotlib`, `Seaborn`, and notebooks. | Native `.fetchdf()`, `.pl()`, Arrow, Parquet, and BI/SQL pipeline integration. | First-class Apache Arrow support; converts to Pandas/NumPy easily via `.to_pandas()` / `.to_numpy()`. |
| **5. Best Use Cases** | Exploratory notebooks (<1M rows), quick prototyping, `scikit-learn` ML pipelines. | Ad-hoc SQL analytics over large CSV/Parquet files, multi-table joins, local analytical warehouse. | High-throughput DataFrame ETL (1M–100M+ rows), multi-core feature engineering, lazy pipelines. |

## 3. Syntax Comparison (Query 5: Net Revenue & Unit Economics)

**Polars (Expressions):**
```python
net_rev = pl.col('order_amount_inr') * (1.0 - pl.col('discount_pct') / 100.0)
df.filter(pl.col('quantity') > 0)
  .with_columns(net_rev.alias('net_revenue_inr'), (net_rev / pl.col('quantity')).alias('rev_per_unit'))
  .group_by('category')
  .agg(pl.col('net_revenue_inr').mean().alias('avg_net_revenue_inr'), pl.col('rev_per_unit').mean().alias('avg_rev_per_unit'))
  .sort('avg_net_revenue_inr', descending=True)
  .head(5)
```

**DuckDB (SQL):**
```sql
SELECT category,
       AVG(order_amount_inr * (1.0 - discount_pct / 100.0)) AS avg_net_revenue_inr,
       AVG((order_amount_inr * (1.0 - discount_pct / 100.0)) / quantity) AS avg_rev_per_unit
FROM orders WHERE quantity > 0
GROUP BY category ORDER BY avg_net_revenue_inr DESC LIMIT 5;
```

**Pandas:**
```python
sub = df[df['quantity'] > 0].copy()
sub['net_revenue_inr'] = sub['order_amount_inr'] * (1.0 - sub['discount_pct'] / 100.0)
sub['rev_per_unit'] = sub['net_revenue_inr'] / sub['quantity']
sub.groupby('category', as_index=False).agg(avg_net_revenue_inr=('net_revenue_inr', 'mean'), avg_rev_per_unit=('rev_per_unit', 'mean')).sort_values('avg_net_revenue_inr', ascending=False).head(5)
```
