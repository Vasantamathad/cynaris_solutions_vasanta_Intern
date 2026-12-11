"""
CRM Database setup for W6D5 Week 6 Project: NL SQL Dashboard on CRM Data.

Generates a reproducible Indian B2B CRM Star Schema SQLite database (`data/indian_crm.db`)
plus a PostgreSQL init script (`data/init_postgres_crm.sql`) for Apache Superset:
- `crm_reps` (15 regional sales executives with quarterly targets)
- `crm_accounts` (200 Indian B2B enterprise/mid-market/SMB accounts)
- `crm_deals` (1,500 pipeline opportunities across funnel stages)
- `crm_activities` (3,000 sales touchpoints: calls, demos, emails, QBRs)
- `vw_crm_pipeline_kpis` (headline CRM executive metrics view)
"""

from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "indian_crm.db"
DEFAULT_PG_SEED_PATH = DATA_DIR / "init_postgres_crm.sql"

RANDOM_SEED = 202606


def _sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return str(val)
    return "'" + str(val).replace("'", "''") + "'"


def ensure_crm_databases(
    db_path: Path = DEFAULT_DB_PATH,
    pg_seed_path: Path = DEFAULT_PG_SEED_PATH,
    force_rebuild: bool = False,
) -> Path:
    """Build and populate `indian_crm.db` and PostgreSQL Docker seed script."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists() and pg_seed_path.exists() and not force_rebuild:
        conn = sqlite3.connect(db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM crm_deals;").fetchone()[0]
            if count > 0:
                return db_path
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    rng = np.random.default_rng(RANDOM_SEED)

    regions = ["South", "West", "North", "East"]
    region_cities = {
        "South": ["Bengaluru", "Hyderabad", "Chennai"],
        "West": ["Mumbai", "Pune", "Ahmedabad"],
        "North": ["Delhi NCR", "Gurgaon", "Noida"],
        "East": ["Kolkata", "Bhubaneswar"],
    }
    pods = ["Enterprise", "Mid-Market", "SMB"]
    rep_names = [
        "Aarav Sharma", "Priya Nair", "Rohan Kulkarni", "Sneha Iyer", "Vikram Malhotra",
        "Ananya Rao", "Karthik Menon", "Meera Deshmukh", "Siddharth Gupta", "Divya Krishnan",
        "Arjun Verma", "Neha Joshi", "Rahul Chatterjee", "Pooja Reddy", "Aditya Kapoor",
    ]

    reps: list[tuple[Any, ...]] = []
    for idx, name in enumerate(rep_names, start=1):
        rep_id = f"REP-{idx:03d}"
        reg = regions[(idx - 1) % len(regions)]
        pod = pods[(idx - 1) % len(pods)]
        quota_cr = {"Enterprise": 12.0, "Mid-Market": 6.5, "SMB": 3.0}[pod]
        reps.append((rep_id, name, reg, pod, round(quota_cr * 1e7, 2)))

    industries = ["FinTech", "E-Commerce", "SaaS", "Manufacturing", "Healthcare", "Logistics", "Retail"]
    segments = ["Enterprise", "Mid-Market", "SMB"]
    seg_probs = [0.25, 0.40, 0.35]

    accounts: list[tuple[Any, ...]] = []
    for idx in range(1, 201):
        acc_id = f"ACC-{idx:04d}"
        reg = str(rng.choice(regions, p=[0.34, 0.30, 0.24, 0.12]))
        city = str(rng.choice(region_cities[reg]))
        seg = str(rng.choice(segments, p=seg_probs))
        ind = str(rng.choice(industries))
        company = f"{city.split()[0]} {ind.split('-')[0]} Corp {idx:03d}"
        emp_count = int(rng.integers(25, 5000))
        accounts.append((acc_id, company, ind, seg, reg, city, emp_count))

    stages = ["Closed Won", "Closed Lost", "Negotiation", "Proposal", "Qualification", "Prospecting"]
    stage_probs = [0.34, 0.24, 0.13, 0.12, 0.10, 0.07]
    lead_sources = ["Inbound Web", "Partner Referral", "Outbound SDR", "LinkedIn Ads", "Trade Event"]
    src_probs = [0.30, 0.22, 0.20, 0.16, 0.12]
    loss_reasons = ["Price / Budget", "Competitor Selected", "No Decision", "Feature Gap"]

    base_start = datetime.date(2025, 1, 1)
    deals: list[tuple[Any, ...]] = []
    for idx in range(1, 1501):
        deal_id = f"DEAL-{idx:05d}"
        acc = accounts[int(rng.integers(0, len(accounts)))]
        acc_id, _, _, seg, _, _, _ = acc
        matching_reps = [r for r in reps if r[3] == seg] or reps
        rep_id = matching_reps[int(rng.integers(0, len(matching_reps)))][0]

        stage = str(rng.choice(stages, p=stage_probs))
        lead_src = str(rng.choice(lead_sources, p=src_probs))
        base_scale = {"Enterprise": 14.8, "Mid-Market": 13.7, "SMB": 12.6}[seg]
        deal_val = round(float(np.exp(rng.normal(loc=base_scale, scale=0.65))), 2)
        prob_map = {
            "Closed Won": 100,
            "Closed Lost": 0,
            "Negotiation": 75,
            "Proposal": 50,
            "Qualification": 25,
            "Prospecting": 10,
        }
        win_prob = prob_map[stage]

        created_dt = base_start + datetime.timedelta(days=int(rng.integers(0, 420)))
        cycle_days = int(rng.integers(12, 110))
        close_dt = created_dt + datetime.timedelta(days=cycle_days) if stage in {"Closed Won", "Closed Lost"} else None
        loss_reason = str(rng.choice(loss_reasons)) if stage == "Closed Lost" else "None"

        deals.append(
            (
                deal_id,
                acc_id,
                rep_id,
                f"{seg} CRM Suite #{idx:04d}",
                stage,
                lead_src,
                deal_val,
                win_prob,
                created_dt.isoformat(),
                close_dt.isoformat() if close_dt else None,
                cycle_days if close_dt else None,
                loss_reason,
            )
        )

    act_types = ["Discovery Call", "Product Demo", "Follow-Up Email", "Executive QBR", "Proposal Review"]
    outcomes = ["Completed", "No Show", "Rescheduled"]
    activities: list[tuple[Any, ...]] = []
    for idx in range(1, 3001):
        act_id = f"ACT-{idx:05d}"
        deal = deals[int(rng.integers(0, len(deals)))]
        deal_id, _, rep_id = deal[0], deal[1], deal[2]
        act_dt = base_start + datetime.timedelta(days=int(rng.integers(0, 450)))
        act_type = str(rng.choice(act_types))
        outcome = str(rng.choice(outcomes, p=[0.80, 0.10, 0.10]))
        duration = int(rng.integers(10, 75)) if outcome == "Completed" else 0
        activities.append((act_id, deal_id, rep_id, act_type, act_dt.isoformat(), outcome, duration))

    ddl_sql = """
    CREATE TABLE IF NOT EXISTS crm_reps (
        rep_id VARCHAR(20) PRIMARY KEY,
        rep_name VARCHAR(100) NOT NULL,
        region VARCHAR(40) NOT NULL,
        segment_pod VARCHAR(40) NOT NULL,
        annual_quota_inr NUMERIC(14, 2) NOT NULL
    );

    CREATE TABLE IF NOT EXISTS crm_accounts (
        account_id VARCHAR(20) PRIMARY KEY,
        account_name VARCHAR(120) NOT NULL,
        industry VARCHAR(60) NOT NULL,
        segment VARCHAR(40) NOT NULL,
        region VARCHAR(40) NOT NULL,
        city VARCHAR(60) NOT NULL,
        employee_count INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS crm_deals (
        deal_id VARCHAR(20) PRIMARY KEY,
        account_id VARCHAR(20) NOT NULL,
        rep_id VARCHAR(20) NOT NULL,
        deal_name VARCHAR(150) NOT NULL,
        stage VARCHAR(40) NOT NULL,
        lead_source VARCHAR(50) NOT NULL,
        deal_value_inr NUMERIC(14, 2) NOT NULL,
        win_probability_pct INTEGER NOT NULL,
        created_date VARCHAR(20) NOT NULL,
        closed_date VARCHAR(20),
        sales_cycle_days INTEGER,
        loss_reason VARCHAR(60) NOT NULL,
        FOREIGN KEY (account_id) REFERENCES crm_accounts(account_id),
        FOREIGN KEY (rep_id) REFERENCES crm_reps(rep_id)
    );

    CREATE TABLE IF NOT EXISTS crm_activities (
        activity_id VARCHAR(20) PRIMARY KEY,
        deal_id VARCHAR(20) NOT NULL,
        rep_id VARCHAR(20) NOT NULL,
        activity_type VARCHAR(50) NOT NULL,
        activity_date VARCHAR(20) NOT NULL,
        outcome VARCHAR(40) NOT NULL,
        duration_mins INTEGER NOT NULL,
        FOREIGN KEY (deal_id) REFERENCES crm_deals(deal_id),
        FOREIGN KEY (rep_id) REFERENCES crm_reps(rep_id)
    );
    """.strip()

    views_sql = """
    CREATE VIEW IF NOT EXISTS vw_crm_pipeline_kpis AS
    SELECT
        COUNT(*) AS total_deals,
        ROUND(CAST(SUM(CASE WHEN stage NOT IN ('Closed Won', 'Closed Lost') THEN deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS open_pipeline_inr_cr,
        ROUND(CAST(SUM(CASE WHEN stage = 'Closed Won' THEN deal_value_inr ELSE 0 END) / 10000000.0 AS NUMERIC), 2) AS closed_won_inr_cr,
        ROUND(
            CAST(
                SUM(CASE WHEN stage = 'Closed Won' THEN 100.0 ELSE 0.0 END) /
                NULLIF(SUM(CASE WHEN stage IN ('Closed Won', 'Closed Lost') THEN 1.0 ELSE 0.0 END), 0) AS NUMERIC
            ),
            2
        ) AS win_rate_pct,
        ROUND(CAST(AVG(sales_cycle_days) AS NUMERIC), 1) AS avg_sales_cycle_days
    FROM crm_deals;
    """.strip()

    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(ddl_sql + "\n" + views_sql)
        conn.executemany("INSERT INTO crm_reps VALUES (?, ?, ?, ?, ?);", reps)
        conn.executemany("INSERT INTO crm_accounts VALUES (?, ?, ?, ?, ?, ?, ?);", accounts)
        conn.executemany("INSERT INTO crm_deals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", deals)
        conn.executemany("INSERT INTO crm_activities VALUES (?, ?, ?, ?, ?, ?, ?);", activities)
        conn.commit()
    finally:
        conn.close()

    pg_lines = ["-- Auto-generated PostgreSQL seed for W6D5 Indian CRM Dashboard", ddl_sql, ""]
    for table_name, rows in (
        ("crm_reps", reps),
        ("crm_accounts", accounts),
        ("crm_deals", deals),
        ("crm_activities", activities),
    ):
        for row in rows:
            pg_lines.append(
                f"INSERT INTO {table_name} VALUES ({', '.join(_sql_literal(v) for v in row)}) ON CONFLICT DO NOTHING;"
            )
    pg_lines.extend(["", views_sql, ""])
    pg_seed_path.parent.mkdir(parents=True, exist_ok=True)
    pg_seed_path.write_text("\n".join(pg_lines), encoding="utf-8")
    return db_path
