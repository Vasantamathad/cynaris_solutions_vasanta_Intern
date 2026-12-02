W5D3: DuckDB — In-Process SQL Analytics on Large Files

1. Project Overview
This project benchmarks DuckDB (in-process SQL OLAP), Polars (multi-threaded Rust DataFrame library), and Pandas across a 100,000-row Indian startup funding transactions CSV, runs 5 analytical queries identically on each engine, compares execution speed and syntax, and provides a 5-criteria comparison table.


2. Project Structure
text
W5D3_DuckDB_Polars/
├── data/
│   └── startup_transactions_100k.csv
├── results/
│   ├── benchmark_results.csv
│   ├── query_outputs.txt
│   └── comparison_report.md
├── logs/
│   └── benchmark_log.txt
├── main.py
├── requirements.txt
├── README.md
└── .gitignore


3. Setup & Execution (Windows PowerShell)

powershell
cd E:\Cynaris_solutions\W5D3_DuckDB_Polars
New-Item -ItemType Directory -Force -Path data, results, logs

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m py_compile main.py
python main.py


4. The 5 Analytical Queries Benchmarked
1. Q1: Industry-level deal count, total funding, and average funding (`GROUP BY industry`).
2. Q2: High-value recent deals (`amount_usd >= 5,000,000` and `year >= 2020`) grouped by `city`.
3. Q3: Top 10 startups by cumulative funding and round count.
4. Q4: Year × Investment Type breakdown (deal count, mean funding, max funding).
5. Q5: Top 5 industries by average funding per employee (`amount_usd / employees`).


## 5. Benchmark Results & Key Findings (Actual Execution)
Observed from `results/benchmark_results.csv`, `results/comparison_report.md`, and `logs/benchmark_log.txt` (`2026-12-01 20:31:34`, `100,000` rows / `7.56 MB`, averaged over `3` runs):

| Operation | Pandas (ms) | DuckDB (ms) | Polars (ms) | Fastest Engine |
|---|---:|---:|---:|---|
| Load CSV | 85.251 | 120.843 | 22.342 | Polars |
| Q1: Industry Aggregation | 7.715 | 5.903 | 4.972 | Polars |
| Q2: Filter + City Grouping | 4.790 | 4.109 | 3.547 | Polars |
| Q3: Top 10 Startups | 7.767 | 7.521 | 6.712 | Polars |
| Q4: Year x Investment Type | 8.577 | 9.128 | 7.504 | Polars |
| Q5: Funding/Employee Top 5 | 14.374 | 5.671 | 4.944 | Polars |
| **TOTAL (Load + 5 Queries)** | **128.474** | **153.175** | **50.021** | **Polars** |

### Key Takeaways
- **Polars was fastest end-to-end (`50.021 ms`)** — `2.57x` faster than Pandas (`128.474 ms`) and `3.06x` faster than DuckDB (`153.175 ms`) thanks to multi-threaded Rust CSV parsing (`22.342 ms`).
- **DuckDB beat Pandas on analytical queries (`32.332 ms` vs `43.223 ms` across Q1–Q5)** — especially on Q5 derived-column aggregation (`5.671 ms` vs `14.374 ms`, `2.53x` faster), while its `CREATE TABLE ... read_csv_auto` ingestion step (`120.843 ms`) dominated total runtime on a 7.56 MB file.
- **Full Comparison:** See [results/comparison_report.md](results/comparison_report.md) for the 5-criteria Pandas vs DuckDB vs Polars comparison table and syntax examples.
