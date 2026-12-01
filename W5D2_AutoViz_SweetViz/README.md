# W5D2: AutoViz & SweetViz — Automated EDA Reports

## 1. Project Overview
This project uses **AutoViz** and **SweetViz** to generate automated Exploratory Data Analysis (EDA) HTML reports on the **Indian Startup Funding** dataset, extracts 3 data-driven insights, compares both tools, and documents a recommendation for business stakeholders.

---

## 2. Project Structure
```text
W5D2_AutoViz_SweetViz/
├── data/
│   └── indian_startup_funding.csv
├── results/
│   ├── autoviz_plots/
│   ├── autoviz_report.html
│   ├── sweetviz_report.html
│   └── eda_comparison_report.md
├── logs/
│   └── eda_log.txt
├── main.py
├── requirements.txt
├── README.md
└── .gitignore
```

---

## 3. Setup & Execution (Windows PowerShell)

```powershell
cd E:\Cynaris_solutions\W5D2_AutoViz_SweetViz
New-Item -ItemType Directory -Force -Path data, results, logs
Copy-Item ..\W5D1_PandasAI\data\indian_startup_funding.csv .\data\indian_startup_funding.csv

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
pip install -r requirements.txt

python -m py_compile main.py
python main.py
```

---

## 4. Viewing the Exported HTML Reports
Open in your default browser from PowerShell:
```powershell
Start-Process .\results\autoviz_report.html
Start-Process .\results\sweetviz_report.html
```

---

## 5. Key Insights & Comparison (Actual Execution)
Observed from `logs/eda_log.txt`, `results/autoviz_report.html`, `results/sweetviz_report.html`, and `results/eda_comparison_report.md` (`2026-12-01 19:31:42`):

- **Execution Times:**
  - **AutoViz:** `9.31s` (`6` interactive Bokeh HTML files exported under `results/autoviz_plots/amount_usd/` + master index `results/autoviz_report.html`)
  - **SweetViz:** `2.60s` (`1` self-contained interactive HTML report at `results/sweetviz_report.html`)
- **Three Key Insights:**
  1. **Extreme Right-Skew in Funding Amounts:** Across `2,073` disclosed rounds, median funding is `$1,750,000.00` while mean funding is `$18,400,344.85` (`10.51x` median), driven by mega-rounds up to `$3,900,000,000.00`.
  2. **High Missingness in Funding Amounts:** `971` of `3,044` rows (`31.9%`) have undisclosed or missing `amount_usd`.
  3. **Geographic & Temporal Concentration:** Top 3 hubs — `Bengaluru` (`842` deals), `Mumbai` (`568` deals), and `New Delhi` (`425` deals) — represent `64.1%` of known-city deals; deal count peaked in `2016` (`993` rounds).
- **Tool Comparison (~98 words) & Stakeholder Recommendation:** See [results/eda_comparison_report.md](results/eda_comparison_report.md) — recommends **SweetViz** for business stakeholders due to its single shareable HTML file and clean executive summary layout.
