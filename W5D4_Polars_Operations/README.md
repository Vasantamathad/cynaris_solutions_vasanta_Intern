W5D4: Polars — High-Performance DataFrame Operations

1. Project Overview
This project explores Polars (multi-threaded Rust DataFrame & Lazy query engine) alongside DuckDB (in-process SQL OLAP) and Pandas on a 100,000-row Indian E-Commerce Orders CSV, benchmarks 5 identical analytical operations, showcases Polars `scan_csv()` lazy query optimization, and provides a 5-criteria comparison table.

2. Project Structure
text
W5D4_Polars_Operations/
├── data/
│   └── ecommerce_orders_100k.csv
├── results/
│   ├── benchmark_results.csv
│   ├── query_outputs.txt
│   └── comparison_report.md
├── logs/
│   └── polars_benchmark_log.txt
├── main.py
├── requirements.txt
├── README.md
└── .gitignore

3. Setup & Execution (Windows PowerShell)

powershell
cd E:\Cynaris_solutions\W5D4_Polars_Operations
New-Item -ItemType Directory -Force -Path data, results, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile main.py
python main.py

 4. The 5 Analytical Operations Benchmarked
1. Q1: Category-level order count, total revenue, and average order value.
2. Q2: Filtered high-value recent orders (`year >= 2023` and `order_amount_inr >= 2000`) grouped by `city` (plus Polars Lazy `scan_csv` + `.explain()` showcase).
3. Q3: Top 10 sellers by cumulative revenue and order count.
4. Q4: Year × Payment Method breakdown (order count, mean, and max order value).
5. Q5: Top 5 categories by average net revenue (after discount) and revenue per unit.

5. Benchmark Results & Key Findings (Actual Execution)

*Executed at `2026-12-02 22:07:30` | Dataset: `100,000` rows (`data/ecommerce_orders_100k.csv`) | Averaged over `3` runs*

| Operation                        |   Pandas (ms) |   DuckDB (ms) |   Polars (ms) | Fastest Engine   |
|:---------------------------------|--------------:|--------------:|--------------:|:-----------------|
| Load CSV                         |        99.899 |       164.718 |        26.773 | Polars           |
| Q1: Category Revenue Summary     |        11.406 |        10.171 |         7.059 | Polars           |
| Q2: Filtered City Revenue        |         8.905 |         6.781 |         6.388 | Polars           |
| Q3: Top 10 Sellers               |         7.099 |         9.125 |        11.543 | Pandas           |
| Q4: Year x Payment Method        |         9.941 |        10.026 |        11.948 | Pandas           |
| Q5: Net Revenue & Unit Economics |        35.569 |         7.946 |        11.457 | DuckDB           |
| TOTAL (Load + 5 Queries)         |       172.819 |       208.767 |        75.168 | Polars           |

- Polars Lazy End-to-End (`pl.scan_csv` + filter + group_by + sort `.collect()`): `15.737 ms` (automatically applies `3/10` column projection and predicate pushdown before reading the CSV).
- Key Takeaways:
  - Polars was fastest end-to-end (`75.168 ms`, `2.30x` faster than Pandas `172.819 ms` and `2.78x` faster than DuckDB `208.767 ms`), driven by multi-threaded Rust CSV parsing (`26.773 ms`).
  - DuckDB outperformed Pandas on query-only total (`44.049 ms` vs `72.920 ms`), especially on Q5 derived-column arithmetic (`7.946 ms` vs `35.569 ms`).
  - See [results/comparison_report.md](results/comparison_report.md) for the full 5-criteria comparison table and Query 5 syntax side-by-side.
