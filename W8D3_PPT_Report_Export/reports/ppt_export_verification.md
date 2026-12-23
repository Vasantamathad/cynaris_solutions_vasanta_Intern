# W8D3: PPT Report Export Verification

- Dataset: `da_b2b_orders.csv` (1250 rows x 31 cols)
- Model: `gemini-fallback:gemini-3.5-flash-lite`
- Summary Word Count: 169 words
- Exported PPTX: `reports/tradesight_ppt_report.pptx` (7 slides, 5 embedded matplotlib charts, 7 speaker-note slides)

## Slide Map

- Slide 1: Title Slide (Report title, dataset metadata, model & date)
- Slide 2: Top 5 Export Revenue Markets - `Top 5 markets drive 49.2% of revenue` (embedded `bar` chart)
- Slide 3: Monthly Revenue Trend - `Peak month 2025-12: INR 184,418,275.37` (embedded `line` chart)
- Slide 4: Shipment Delivery Performance - `52.32% orders delivered late (654/1250)` (embedded `bar` chart)
- Slide 5: FX Gain / Loss by Indian Port - `Net FX impact: INR -1,230,050.67` (embedded `bar` chart)
- Slide 6: Compliance Exception Drivers - `1250 flagged orders (avg 1.21 delay days)` (embedded `barh` chart)
- Slide 7: AI Executive Summary & Strategic Recommendations

## Executive Summary

An analysis of the da_b2b_orders export dataset reveals total realized revenue of INR 1,724,140,493.69 across 1,250 shipments. Concentration risk is evident, as the top five markets drive 49.2 percent of total earnings, with Japan leading at INR 189,225,440.12. Operations spanned 14 active billing months, achieving a monthly average revenue of INR 123,152,892.41, peaking sharply in December 2025 at INR 184,418,275.37. Delivery performance requires immediate intervention, given that 52.32 percent of orders, totaling 654 shipments, were delivered late. Specifically, 416 shipments met on-time targets while 114 faced customs holds or delays. Across all flagged orders, compliance exceptions averaged 1.21 delay days, led by 40 instances of customs inspection holds that created avoidable clearance bottlenecks. Financially, foreign exchange management resulted in a net loss of INR -1,230,050.67. Chennai Port recorded the worst regional loss at INR -1,331,604.43, whereas Ennore Port yielded a positive FX gain of INR +265,851.55. These metrics demonstrate that securing logistics capacity, accelerating customs clearance, and hedging currency exposure are vital for protecting operational margins and revenue growth.

## Recommendations

1. Prioritize carrier capacity and key-account retention in the top five export markets to protect nearly half of total realized revenue.
2. Implement pre-dispatch document audits and tighter transit SLA tracking to eliminate customs inspection holds and reduce the 52.32 percent late-delivery rate.
3. Apply targeted currency hedging on high-volume receivables routed through Chennai Port to mitigate adverse foreign exchange losses.
