W5D1: PandasAI – Natural Language to DataFrame Operations

1. Project Overview
This project explores PandasAI for querying tabular datasets in plain English and compares AI-generated results against deterministic Pandas data analysis using the Indian Startup Funding dataset. It also implements structured error handling and timestamped logging to ensure failed LLM queries never crash the pipeline.

---

2. Learning Objectives
- Load, inspect, and clean a real-world, messy CSV dataset using Pandas.
- Configure PandasAI with an OpenAI LLM using environment variables (`.env`).
- Execute 10 natural-language analytical queries and store structured results.
- Benchmark PandasAI outputs against conventional Pandas calculations for accuracy.
- Implement production-style exception handling and secure logging (never exposing API keys).

---

3. Technologies Used
- Python, (3.10 / 3.11 recommended for PandasAI compatibility)
- Pandas – Data loading, cleaning, grouping, and manual benchmarking
- PandasAI, pandasai-openai, & pandasai-litellm – Natural-language DataFrame querying (supports Google Gemini via LiteLLM and OpenAI)
- python-dotenv – Secure `.env` configuration
- Matplotlib & Seaborn – Visualization stack required by PandasAI
- Python `logging` – Timestamped `INFO`, `WARNING`, and `ERROR` logs
- Git & GitHub – Version control and feature-branch workflow

---

4. Dataset Description & Cleaning Notes
- File: `data/indian_startup_funding.csv`
- Raw Columns:
  `Sr No`, `Date dd/mm/yyyy`, `Startup Name`, `Industry Vertical`, `SubVertical`, `City  Location`, `Investors Name`, `InvestmentnType`, `Amount in USD`, `Remarks`
- Cleaning Performed in `clean_dataset()`:
  - Standardized column names (fixing double spaces in `City  Location` and the typo in `InvestmentnType`).
  - Decoded literal escaped UTF-8 strings (e.g., `\xc2\xa0`, `\xe2\x80\x99`).
  - Parsed Indian comma-formatted USD amounts (e.g., `"20,00,00,000"`) into numeric floats and converted `"undisclosed"`, `"unknown"`, and `"N/A"` to `NaN`.
  - Fixed malformed date strings and extracted a `year` column.
  - Standardized common city/category variants (e.g., `Bangalore` -> `Bengaluru`, `Gurugram` -> `Gurgaon`, `eCommerce` -> `E-Commerce`).

---

5. Setup & Virtual Environment (Windows PowerShell)

Step 1: Navigate to Project Directory
```powershell
cd E:\Cynaris_solutions\W5D1_PandasAI
```

Step 2: Create & Activate Virtual Environment
*(PandasAI officially supports Python 3.8–3.11. If you have Python 3.11 installed, use `py -3.11 -m venv venv`.)*
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, run:
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
.\venv\Scripts\Activate.ps1
```

Step 3: Install Dependencies
```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

6. API Key Configuration
1. Open `.env` in `E:\Cynaris_solutions\W5D1_PandasAI\.env`.
2. Configure either a Google Gemini API key (via `pandasai-litellm`) or an OpenAI API key:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini/gemini-3.5-flash-lite
   OPENAI_API_KEY=your_actual_openai_api_key_here
   ```
3. Never commit `.env` to GitHub (it is excluded via `.gitignore`).

> Note: If no API key is configured, `main.py` automatically marks PandasAI queries as `UNAVAILABLE` (without fabricating responses) while still running full dataset inspection and Manual Pandas analysis.

---

 7. How to Run the Project (Windows PowerShell)
Run the main analysis pipeline from `E:\Cynaris_solutions\W5D1_PandasAI`:
```powershell
python main.py
```

To also run the built-in error-handling verification tests (missing file, empty DataFrame, invalid key, simulated query failure):
```powershell
python main.py --verify-error-handling
```

To verify Python syntax compilation:
```powershell
python -m py_compile main.py
```

---

8. The 10 Natural-Language Queries
1. How many startups are present in the dataset?
2. Which city has the highest number of startups?
3. Which industry received the highest total funding?
4. What is the average funding amount?
5. Which startup received the highest funding?
6. What are the top 5 most funded startups?
7. Which investment type is most common?
8. Which year recorded the highest funding?
9. Which cities have the most startup activity?
10. What are the top 5 industries based on total funding?

---

9. PandasAI vs Manual Pandas Comparison
Three benchmark queries (Queries 1, 3, and 5) are executed in both PandasAI and Manual Pandas and compared side by side in:
- `results/comparison_results.csv`
- `results/comparison_report.md`

---

10. Error Handling & Logging
All `INFO`, `WARNING`, and `ERROR` events are stored with timestamps in:
- `logs/error_log.txt`

Handled scenarios:
- Missing or unreadable dataset files
- Empty datasets
- Missing or invalid OpenAI API keys
- API connection/timeout errors and empty LLM responses
- Invalid/empty queries and unexpected types
- Redaction of API key patterns so secrets are never written to logs
- Continuation of remaining queries if any single query fails

---

11. Output Files
- `results/dataset_summary.csv` – Column-level data types, missing counts/percentages, unique counts, and samples
- `results/pandasai_answers.txt` – Readable report of all 10 PandasAI queries
- `results/pandasai_answers.csv` – Structured table of query numbers, questions, answers, status, and errors
- `results/comparison_results.csv` – Structured comparison of 3 selected queries
- `results/comparison_report.md` – Detailed analysis of PandasAI vs Manual Pandas
- `logs/error_log.txt` – Timestamped execution and error logs

---

12. Key Findings (Actual Execution)
Observed from `results/dataset_summary.csv`, `results/pandasai_answers.csv`, `results/comparison_results.csv`, and `logs/error_log.txt` on `2026-11-30`:

- Dataset Scale & Quality:
  - Loaded `3,044` funding records across `10` raw columns (`0` exact duplicate rows); standardized to `11` cleaned columns (adding `year`).
  - `967` rows (`31.77%`) had undisclosed, missing, or non-numeric funding amounts (stored as `NaN`), leaving `2,077` disclosed funding entries.
  - `1` row (`0.03%`) could not be parsed to a valid date; `180` rows (`5.91%`) lacked `city_location`, and `171` rows (`5.62%`) lacked `industry_vertical`.
- Manual Pandas Benchmark Results:
  - Startups in Dataset: `2,349` unique startup names (case-insensitive) across `3,044` total funding records (`2,459` exact-case unique names before case folding).
  - Top City by Startup Activity:`Bengaluru` (`841` deals).
  - Top Funded Industry: `E-Commerce` with `$8,261,735,692.54` in total disclosed funding.
  - Average Funding Amount:`$22,332,168.97` (across `2,077` disclosed deals).
  - Highest Funded Startup:`Flipkart` with `$4,059,700,000.00` cumulative total funding; single largest round was `Rapido Bike Taxi` at `$3,900,000,000.00`.
  - Most Common Investment Type: `Private Equity` (`1,357` deals).
  - Highest Funding Year:`2015` (`$16,892,422,448.00`).
- PandasAI Execution Results (Live Run via `gemini/gemini-3.5-flash-lite`):
  - All `10` natural-language queries completed with status `SUCCESS` (`0` failures) at `2026-11-30 21:28:50`:
    1. Startups in dataset:`2459` (exact-case unique `startup_name` count)
    2. Top city: `Bengaluru`
    3. Top industry by funding: `E-Commerce`
    4. Average funding:`$22,332,168.97` (`22332168.96688493`)
    5. Highest funded startup: `Rapido Bike Taxi` (single-round maximum)
    6. Top 5 funded startups: `Flipkart`, `Rapido Bike Taxi`, `Paytm`, `News in shorts`, `Loylty Rewards`
    7. Most common investment type: `Private Equity`
    8. Highest funding year: `2015`
    9. Top startup-activity cities: `Bengaluru`, `Mumbai`, `New Delhi`, `Gurgaon`, `Pune`
    10. Top 5 industries by funding: `E-Commerce`, `Consumer Internet`, `Transportation`, `Technology`, `News Aggregator mobile app`
- PandasAI vs Manual Pandas Comparison Takeaways:
  - Query 1 (Match: `Yes`): PandasAI returned `2459` (exact-case unique names), closely matching Manual Pandas (`2,349` case-insensitive unique names across `3,044` rows).
  - Query 3 (Match: `Yes`):Both PandasAI and Manual Pandas identified `E-Commerce`.
  - Query 5 (Match: `Partial`): PandasAI picked the single largest funding round (`Rapido Bike Taxi`, `$3.90B`), whereas Manual Pandas cumulative grouping showed `Flipkart` had the highest total funding (`$4.06B`) across multiple rounds (which PandasAI itself ranked #1 in Query 6).
- Error Handling & Logging Verification:
  - Verified in `logs/error_log.txt`: missing dataset file, empty DataFrame, missing/placeholder API key, simulated network failure (`ConnectionError`), empty LLM response (`ValueError`), and invalid empty query were all logged with timestamps (`INFO`, `WARNING`, `ERROR`), API key patterns were redacted to `[REDACTED_API_KEY]`, and subsequent queries continued executing cleanly.

---

13. Limitations & Conclusion
- Limitations: Natural-language queries depend on LLM availability, API quotas, and clean schemas; ambiguous phrasing (e.g., total funding rounds vs unique startups) can produce different interpretations than manual Pandas code.
- Conclusion: PandasAI accelerates initial data exploration, while conventional Pandas remains essential for verifiable, reproducible, production-grade analytics.
