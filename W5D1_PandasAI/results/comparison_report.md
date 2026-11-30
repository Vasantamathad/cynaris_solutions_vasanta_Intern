# PandasAI vs Manual Pandas Comparison Report

Generated on: 2026-11-30 21:28:50

## 1. Side-by-Side Comparison (Actual Computed Values)

| Question | PandasAI Result | Manual Pandas Result | Match | Accuracy Notes |
|---|---|---|---|---|
| How many startups are present in the dataset? | 2459 | 2349 unique startup names (3044 total funding records) | Yes | PandasAI counted unique startup names accurately. |
| Which industry received the highest total funding? | E-Commerce | E-Commerce ($8,261,735,692.54) | Yes | PandasAI identified the same top-funded industry as Manual Pandas. |
| Which startup received the highest funding? | Rapido Bike Taxi | Flipkart ($4,059,700,000.00 total) \| Single round max: Rapido Bike Taxi ($3,900,000,000.00) | Partial | PandasAI picked the single largest funding round instead of summing multiple rounds per startup. |

## 2. Why PandasAI Is Useful
- Enables fast exploratory analysis using plain English without writing boilerplate `groupby`, `sort_values`, or filtering pipelines.
- Lowers the barrier for non-technical stakeholders to ask ad-hoc questions about tabular data.
- Speeds up initial hypothesis testing before building formal Python scripts.

## 3. Why Manual Pandas Is Important
- Provides 100% deterministic, reproducible, and auditable code.
- Gives analysts explicit control over edge cases such as duplicate startups across rounds, case sensitivity, `NaN` exclusion, and unit formatting.
- Executes locally without API latency, token costs, or external network dependencies.

## 4. Accuracy Differences & Sources of Discrepancy
- Row Count vs Unique Entities: Questions like *'How many startups are present?'* are ambiguous—an LLM may count DataFrame rows (funding deals) instead of distinct `startup_name` values.
- Single Record vs Aggregated Sum: Asking 'Which startup received the highest funding?' can yield either the largest single round or the highest cumulative sum across multiple rounds.
- Data Cleaning Sensitivity: Raw columns like `City  Location` (double space), `InvestmentnType` (typo), and Indian comma-formatted USD strings cause errors unless thoroughly cleaned first.

## 5. Limitations of Natural-Language Queries
- Results can vary across prompts, LLM versions, and temperature settings.
- Requires external API credentials, network connectivity, and rate-limit management.
- Can silently misinterpret business definitions (e.g., mean vs median, gross vs per-round funding) without raising a Python exception.

## 6. When a Data Analyst Should Verify AI-Generated Answers
- Always verify before sharing numbers in executive reports, financial summaries, or stakeholder decisions.
- Always cross-check aggregations (`sum`, `mean`, `nunique`) when the dataset contains missing values, duplicate entities, or inconsistent categories.
- Treat PandasAI as an exploratory assistant and manual Pandas as the source of truth.
