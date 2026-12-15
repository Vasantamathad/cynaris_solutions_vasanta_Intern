W7D2: CIA Auto EDA (AutoViz, SweetViz, and ydata-profiling Integration)

Data Analyst Intern 3M - Week 7, Day 2

Why Auto EDA Matters

When a dataset arrives from operations or finance, analysts spend a lot of time writing repetitive code just to check missing values, outliers, data types, and basic distributions. Automated EDA tools like AutoViz, SweetViz, and ydata-profiling generate those checks in seconds from one function call. In Indian companies - from early-stage D2C startups to large IT teams at Infosys and TCS - analysts use auto EDA right after data ingestion so they can catch schema breaks early and focus their manual Pandas or SQL time on real business questions.

Files in This Folder

-`main.py` - loads `da_b2b_orders.csv` (1,250 Indian export orders, 31 columns), writes `reports/eda_summary.json`, runs AutoViz HTML export, runs SweetViz HTML export, and optionally runs ydata-profiling with `--with-ydata`.
-`requirements.txt` - pinned compatible dependencies for Python 3.10 (`numpy<2.0.0`, `setuptools<81`, `autoviz`, `sweetviz`, `pandas`, `pytest`).
-`tests/test_eda.py` - checks CSV loading and summary calculations.

How to Run
Create and activate a virtual environment, install dependencies, and run the script:

powershell
python -m venv W7D2_CIA_AutoEDA/.venv
W7D2_CIA_AutoEDA\.venv\Scripts\Activate.ps1
pip install -r W7D2_CIA_AutoEDA/requirements.txt
python -m pytest W7D2_CIA_AutoEDA/tests/test_eda.py -v
python W7D2_CIA_AutoEDA/main.py

Generated outputs after running `main.py`:
-`W7D2_CIA_AutoEDA/reports/autoviz_html/` (AutoViz HTML charts)
-`W7D2_CIA_AutoEDA/reports/sweetviz_report.html` (SweetViz HTML report)
-`W7D2_CIA_AutoEDA/reports/eda_summary.json` (computed metrics)

Optional ydata-profiling run (if `ydata-profiling` is installed):

powershell
pip install ydata-profiling
python W7D2_CIA_AutoEDA/main.py --with-ydata

Three Key Insights from `da_b2b_orders.csv`

1.High late-delivery share:Out of 1,250 export shipments, 654 orders (52.32%) were marked `Delivered Late`, while only 416 orders were `Delivered On-Time`. Another 114 orders hit `Customs Hold / Delayed`, which points to a serious fulfillment bottleneck across export lanes.
2.Customs compliance flags drive transit delays: Exactly 198 orders (15.84%) were flagged with `Exception Flagged`, and those flagged shipments averaged 30.05 transit days compared to the overall dataset average of 22.5 days, with `Customs Inspection Hold` causing an average delay of 8.28 days.
3.Currency losses concentrate at Chennai Port: Net FX gain/loss differs sharply by Indian origin port. `Chennai Port (INMAA)` recorded a net FX loss of -1,331,604.43 INR and `Kattupalli Port (INKAT)` lost -164,297.79 INR, whereas `Ennore Port (INENR)` showed a net gain of +265,851.55 INR, with `EUR` being the worst-performing settlement currency.

SweetViz vs AutoViz (100-Word Comparison)

SweetViz and AutoViz approach automated exploratory data analysis from different angles. SweetViz produces a single self-contained HTML summary showing missing values, numeric distributions, category frequencies, and feature associations in a clean layout that non-technical managers can open and read without setup. AutoViz focuses on automated chart generation across variable pairs, violin plots, scatter plots, and correlation heatmaps, exporting separate HTML or PNG visuals for deeper pattern discovery. While AutoViz gives analysts stronger multi-variable visual coverage on the 31-column export dataset, SweetViz is faster to scan, lighter to share over email or Slack, and avoids chart overload during stakeholder reviews.

Stakeholder Recommendation

For business stakeholders (such as logistics leads, finance managers, and client account heads), I recommend SweetViz. Stakeholders usually want one clean HTML file they can open in a browser to check missing fields, top categories, and key variable relationships without clicking through dozens of separate chart files. AutoViz is better suited for internal data analysts during early feature exploration because it produces many detailed plots (scatter, violin, and pairwise views), which can overwhelm non-technical readers. Using SweetViz for stakeholder sign-off and AutoViz for analyst deep dives gives both groups what they need.
