# W7D4: Vanna 10-Query Verification Report

- **Provider / Model:** `gemini` / `gemini/gemini-3.5-flash-lite`
- **Database:** `tradesight.db`
- **Training Q&A Pairs:** 5
- **Endpoint E2E Succeeded:** 10/10
- **Exact Output Match vs Manual SQL:** 10/10

| # | Question | Status | Rows | Matches Manual SQL |
|---|---|---|---:|---|
| Q1 | What are the top destination countries by realized revenue? | success | 10 | True |
| Q2 | Which five customers generated the most gross profit? | success | 5 | True |
| Q3 | Show monthly realized revenue for 2025. | success | 12 | True |
| Q4 | What is the net foreign-exchange gain or loss by Indian origin port? | success | 3 | True |
| Q5 | Compare on-time delivery rates across shipping modes. | success | 2 | True |
| Q6 | Which five products generated the most realized revenue? | success | 5 | True |
| Q7 | What is the average transit time by destination country? | success | 12 | True |
| Q8 | How many flagged orders are there for each compliance issue? | success | 6 | True |
| Q9 | Show realized revenue by settlement currency. | success | 10 | True |
| Q10 | How many delayed orders were dispatched each month in 2025? | success | 12 | True |
