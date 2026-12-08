# W6D2 CIA Mentor Mode Interaction Log

## Interaction 1 — Full Stack / Role Mentor Code Review (Pre-Commit)
- **Date:** 2026-12-08
- **Mode:** CIA -> Full Stack / Role Mentor Mode
- **Reviewed Modules:**
  - `db_setup.py`
  - `vanna_trainer.py`
  - `api.py`
  - `main.py`
  - `tests/test_w6d2_custom_vanna.py`
- **Review Findings & Safeguards Verified:**
  1. **Domain SQL Pattern Coverage:** Vanna training store includes 5 DDL definitions (Star Schema + KPI view), 4 domain business-glossary rules (RoDTEP incentive rate formula, CTE + window patterns, SLA delivery denominator rule, FX volatility tiering), and 5 custom Q&A pairs.
  2. **Read-Only CTE Safety:** `validate_read_only_sql()` supports `WITH ... SELECT` CTE queries while rejecting multi-statement `;` chains and any write/DDL tokens (`DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `ATTACH`, `CREATE`, `REPLACE`, `PRAGMA`).
  3. **Concurrency & Isolation:** `TradeSightCustomVanna.connect_sqlite_threadsafe()` opens and closes short-lived per-query connections inside FastAPI/Uvicorn worker threads with zero file locks on Windows.

---

## Interaction 2 — Custom Pattern Accuracy & API Telemetry Design
- **Date:** 2026-12-08
- **Mode:** CIA -> Role Mentor Mode (SQL Pattern Verification & Endpoint Response)
- **Improvements Applied:**
  1. Added `detect_sql_patterns()` so `POST /cia/sql-analyst` reports exact SQL constructs used (`CTE (WITH)`, `Window Function (OVER)`, `CASE Expression`, `Star Schema JOIN`, `Aggregation (GROUP BY)`).
  2. Exposed `matched_training_examples` in the API response for RAG observability during viva and manual SQL audits.
  3. Verified all 10 custom domain NL queries (`NL-01`..`NL-10`) against manual ground-truth SQL queries.
