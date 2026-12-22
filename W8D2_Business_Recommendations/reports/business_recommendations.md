# W8D2: Business Recommendations - AI Narrative from Analytics

- Dataset: `da_b2b_orders.csv` (1250 rows x 31 cols)
- Model: `gemini-fallback:gemini-3.5-flash-lite`
- Narrative Word Count: 192 words
- Exported PowerPoint: `reports/tradesight_business_recommendations.pptx` (7 slides: 1 title + 5 insights + 1 recommendations)

## AI Executive Narrative

An analysis of the da_b2b_orders.csv dataset reveals critical operational vulnerabilities across supply chain corridors and financial structures. Total operational costs reached INR 1,229,409,605.95 across 1,250 shipments, with COGS consuming 90.19 percent, while shipping and customs handling account for 8.03 percent and 1.78 percent respectively. Although the average profit margin stands at 30.39 percent, overall reliability suffers significantly. A total of 768 out of 1,250 orders experienced delays, representing a 61.44 percent failure rate. Customs holds affected 114 shipments and 198 orders faced exception flags, generating an average compliance delay of 7.62 days. Shipping mode comparisons show Sea Freight averaging INR 74,703.51 per order with a 33.27 percent on-time delivery rate across 1,031 orders, while Air Cargo averages INR 99,146.47 with a 33.33 percent on-time rate across 219 orders. Currency and port volatility further erode profitability, driven by a total net foreign exchange loss of INR -1,230,050.67 across 10 currencies, led by EUR at INR -1,307,524.42 and Chennai Port at INR -1,331,604.43. Meanwhile, revenue generation concentrates heavily in top corridors like Japan at INR 189,225,440.12, Singapore at INR 169,836,440.14, and the United States at INR 166,832,909.22, alongside flagship SKU PRD-105 delivering INR 579,800,453.20.

## Prioritized Business Recommendations

| Priority | Owner | Target KPI | Action |
|---|---|---|---|
| P1 - High | Supply Chain Lead | Reduce compliance delays below 3 days | Implement pre-clearance document validation to eliminate customs detention penalties on flagged shipments. |
| P2 - Medium | Treasury Lead | Neutralize net FX losses of INR 1,230,050.67 | Hedge EUR-denominated receivables and shorten booking-to-settlement windows to mitigate port exchange exposure. |
| P3 - Low | Logistics Director | Improve on-time delivery above 50 percent | Shift time-sensitive high-margin orders selectively to faster lanes and renegotiate sea freight service level agreements. |
