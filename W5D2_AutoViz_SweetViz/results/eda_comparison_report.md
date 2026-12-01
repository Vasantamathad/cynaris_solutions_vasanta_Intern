# W5D2: AutoViz & SweetViz – Automated EDA Comparison Report

*Generated At: 2026-12-01 19:41:16*

## 1. Execution Summary
- **AutoViz Execution Time:** 4.42s (6 HTML plot file(s) exported; master index at `results/autoviz_report.html`)
- **SweetViz Execution Time:** 2.3s (single self-contained dashboard at `results/sweetviz_report.html`)

## 2. Three Key Insights Identified from Automated EDA
1. **Extreme Right-Skew in Funding Amounts:** Across 2073 disclosed funding rounds, the median deal size is `$1,750,000.00` while the mean is `$18,400,344.85` (10.51x higher than median), driven by mega-rounds up to `$3,900,000,000.00`.
2. **High Missingness in Financial & Sub-Sector Columns:** `971` of `3044` rows (`31.9%`) have undisclosed or missing `amount_usd` values, meaning total-funding rankings reflect disclosed deals rather than all startup activity.
3. **Strong Geographic & Temporal Concentration:** The top 3 startup hubs—Bengaluru (842 deals), Mumbai (568 deals), New Delhi (425 deals)—account for `64.1%` of all deals with known cities, and startup deal volume peaked in `2016` with `993` funding rounds.

## 3. AutoViz vs SweetViz Comparison (~98 words)
AutoViz and SweetViz both automate exploratory data analysis in seconds, yet they serve different analytical workflows. AutoViz automatically cleans high-cardinality features and produces rich interactive Bokeh charts (scatter, violin, bar, and correlation heatmaps) grouped by chart type, making it ideal for spotting outliers and skewed distributions quickly. However, it scatters outputs across multiple HTML files. SweetViz, by contrast, packages the entire dataset—summary statistics, missing-value percentages, distinct counts, histograms, and feature associations—into one polished, self-contained HTML dashboard. While SweetViz offers fewer plot varieties than AutoViz, its unified layout is far easier to read, share, and navigate without coding knowledge.

## 4. Business Stakeholder Recommendation
**Recommendation: SweetViz**

For business stakeholders (founders, product managers, finance teams, and leadership), **SweetViz** is the stronger choice because:
- **Single Shareable File:** Delivers one self-contained `sweetviz_report.html` file that opens cleanly in any browser via email or Slack—no folder of separate chart files needed.
- **Executive Readability:** Displays missing-value %, category shares, min/median/max statistics, and visual distributions side by side in a clean card layout.
- **Zero Statistical Overload:** Focuses on high-signal summaries and feature associations rather than overwhelming non-technical readers with dozens of raw diagnostic plots.
- *(AutoViz remains a great companion for data analysts during technical deep-dives when exploring target relationships or outlier distributions.)*
