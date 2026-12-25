import io
import math
import os
import re
import uuid
from pathlib import Path

import httpx
import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / "W5D1_PandasAI" / ".env", override=False)

SAMPLE_CSV_BYTES = (
    b"order_id,order_date,origin_port,destination_country,shipping_mode,shipment_status,"
    b"compliance_status,order_value_inr_realized,gross_profit_inr,fx_gain_loss_inr,profit_margin_pct,transit_days,shipping_cost_inr\n"
    b"ORD-1001,2025-11-10,Chennai Port (INMAA),Netherlands,Sea Freight,Delivered Late,Compliant,639298.81,144538.16,-19035.24,22.61,34,74200.00\n"
    b"ORD-1002,2025-11-18,Chennai Port (INMAA),United Kingdom,Sea Freight,Delivered Late,Compliant,2993292.30,931302.66,-59746.01,31.11,33,91500.00\n"
    b"ORD-1003,2025-12-02,Chennai Port (INMAA),Saudi Arabia,Sea Freight,Customs Hold / Delayed,Exception Flagged,180484.64,47849.81,-1993.24,26.51,25,68400.00\n"
    b"ORD-1004,2025-12-11,Ennore Port (INENR),Japan,Sea Freight,Delivered On-Time,Compliant,52592.44,17920.85,1382.58,34.07,18,45100.00\n"
    b"ORD-1005,2025-12-20,Kattupalli Port (INKAT),Singapore,Air Cargo,Delivered On-Time,Compliant,6890360.05,1568426.56,-108777.54,22.76,6,118000.00\n"
)

app = FastAPI(
    title="Week 8 AI Data Platform (CIA)",
    description="Unified CSV Upload, Auto EDA Insights, NL Chart Queries, Groq Executive Summary, and 7-Slide PPTX Export.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

sessions = {}


class QueryRequest(BaseModel):
    session_id: str = Field(..., description="Session ID from /api/upload-csv or /api/load-sample")
    question: str = Field(..., min_length=2, description="Analytical question to run on the dataset")


class SummaryRequest(BaseModel):
    session_id: str = Field(..., description="Session ID from /api/upload-csv or /api/load-sample")


@app.exception_handler(Exception)
async def safe_error_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=400,
        content={"detail": f"Request could not be processed: {type(exc).__name__}"},
    )


def _num(val, digits=2):
    try:
        f = float(val)
    except Exception:
        return 0.0
    if not math.isfinite(f):
        return 0.0
    return round(f, digits)


def build_eda_insights(df, filename):
    rows = len(df)
    cols = len(df.columns)
    needed = {
        "order_value_inr_realized",
        "gross_profit_inr",
        "profit_margin_pct",
        "shipment_status",
        "compliance_status",
        "transit_days",
        "origin_port",
        "fx_gain_loss_inr",
        "destination_country",
    }
    if needed.issubset(df.columns):
        rev = _num(df["order_value_inr_realized"].sum())
        gp = _num(df["gross_profit_inr"].sum())
        margin = _num(df["profit_margin_pct"].mean())
        late_cnt = int((df["shipment_status"] == "Delivered Late").sum())
        late_pct = round((late_cnt / rows) * 100, 2)
        flagged = df[df["compliance_status"] == "Exception Flagged"]
        flag_pct = round((len(flagged) / rows) * 100, 2)
        avg_transit = _num(df["transit_days"].mean())
        port_fx = df.groupby("origin_port")["fx_gain_loss_inr"].sum().round(2)
        top3 = (
            df.groupby("destination_country")["gross_profit_inr"]
            .sum()
            .sort_values(ascending=False)
            .head(3)
            .round(2)
        )
        low_port = str(port_fx.idxmin()) if len(port_fx) else "N/A"
        low_port_val = _num(port_fx.min()) if len(port_fx) else 0.0
        top_country = str(top3.index[0]) if len(top3) else "N/A"
        return [
            {
                "title": "Revenue and Margin",
                "metric": f"INR {rev:,.2f} realized revenue",
                "points": [f"{rows} orders across {cols} columns.", f"Gross profit INR {gp:,.2f} ({margin:.2f}% avg margin)."],
            },
            {
                "title": "Late Delivery Rate",
                "metric": f"{late_pct}% orders delivered late ({late_cnt}/{rows})",
                "points": [f"Average transit time is {avg_transit} days."],
            },
            {
                "title": "Compliance Exceptions",
                "metric": f"{len(flagged)} flagged orders ({flag_pct}%)",
                "points": ["Compliance holds extend clearance timelines."],
            },
            {
                "title": "FX Impact by Port",
                "metric": f"Net FX: INR {_num(df['fx_gain_loss_inr'].sum()):,.2f}",
                "points": [f"Lowest port: {low_port} (INR {low_port_val:,.2f})."],
            },
            {
                "title": "Top Profit Markets",
                "metric": f"Top market: {top_country}",
                "points": [f"{c}: INR {_num(v):,.2f}" for c, v in top3.items()],
            },
        ]

    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    insights = [
        {"title": "Dataset Size", "metric": f"{rows} rows x {cols} cols", "points": [f"Loaded from {filename}."]}
    ]
    for i in range(1, 5):
        if i - 1 < len(num_cols):
            c = num_cols[i - 1]
            insights.append(
                {
                    "title": f"Metric: {c}",
                    "metric": f"Sum = {_num(df[c].sum()):,.2f}",
                    "points": [f"Mean = {_num(df[c].mean()):,.2f}"],
                }
            )
        elif cat_cols:
            c = cat_cols[0]
            vc = df[c].astype(str).value_counts().head(2)
            insights.append(
                {
                    "title": f"Top Categories: {c}",
                    "metric": f"{df[c].nunique()} unique values",
                    "points": [f"{k}: {v} rows" for k, v in vc.items()],
                }
            )
        else:
            insights.append({"title": f"Check {i}", "metric": "Valid CSV", "points": [f"{rows} records."]})
    return insights


def run_nl_query(df, question):
    q = question.lower()
    if "port" in q or "fx" in q:
        if {"origin_port", "fx_gain_loss_inr"}.issubset(df.columns):
            grp = df.groupby("origin_port")["fx_gain_loss_inr"].sum().round(2)
            return (
                f"Net FX gain/loss computed across {len(grp)} origin ports.",
                "bar",
                [str(k) for k in grp.index],
                [_num(v) for v in grp.values],
            )
    if "status" in q or "late" in q or "delivery" in q:
        if "shipment_status" in df.columns:
            vc = df["shipment_status"].value_counts()
            return (
                f"Shipment status distribution across {len(df)} orders.",
                "doughnut",
                [str(k) for k in vc.index],
                [_num(v) for v in vc.values],
            )
    if "mode" in q or "shipping" in q:
        if {"shipping_mode", "shipping_cost_inr"}.issubset(df.columns):
            grp = df.groupby("shipping_mode")["shipping_cost_inr"].mean().round(2)
            return (
                "Average shipping cost (INR) by shipping mode.",
                "bar",
                [str(k) for k in grp.index],
                [_num(v) for v in grp.values],
            )
    if {"destination_country", "gross_profit_inr"}.issubset(df.columns):
        grp = df.groupby("destination_country")["gross_profit_inr"].sum().sort_values(ascending=False).head(6).round(2)
        return (
            f"Top {len(grp)} destination countries by total gross profit (INR).",
            "bar",
            [str(k) for k in grp.index],
            [_num(v) for v in grp.values],
        )

    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if num_cols:
        means = [_num(df[c].mean()) for c in num_cols[:6]]
        return f"Average values across {len(df)} records.", "bar", num_cols[:6], means
    return f"Loaded {len(df)} rows across {len(df.columns)} columns.", "bar", list(df.columns[:5]), [float(len(df))] * min(5, len(df.columns))


def generate_summary_and_recs(insights, filename):
    insight_text = "\n".join(
        f"{i}. {item['title']} ({item['metric']}): {' '.join(item['points'])}"
        for i, item in enumerate(insights, start=1)
    )
    prompt = (
        f"Dataset: {filename}\nInsights:\n{insight_text}\n\n"
        "Write a concise ~200-word executive summary using only the numbers above. "
        "Then write 'RECOMMENDATIONS:' followed by 3 numbered business action items."
    )

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            from groq import Groq

            model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
            client = Groq(api_key=groq_key)
            res = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=500,
            )
            raw = res.choices[0].message.content or ""
            if raw.strip():
                return _split_summary(raw, model)
        except Exception:
            pass

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").replace("gemini/", "")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            r = httpx.post(url, params={"key": gemini_key}, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25.0)
            if r.status_code == 200:
                parts = r.json()["candidates"][0]["content"]["parts"]
                raw = "".join(p.get("text", "") for p in parts)
                if raw.strip():
                    return _split_summary(raw, f"gemini:{model}")
        except Exception:
            pass

    summary = (
        f"Executive review of {filename} summarizes the operational and financial baseline across the uploaded data. "
        + " ".join(f"{item['title']} shows {item['metric']} ({' '.join(item['points'])})." for item in insights)
        + " Addressing late shipment bottlenecks, compliance exception holds, currency loss concentration, and "
        "margin-leading export corridors gives management clear near-term levers to strengthen profitability and service levels."
    )
    recs = [
        "Introduce pre-shipment compliance checks to reduce customs clearance delays.",
        "Hedge FX exposure at high-loss origin ports and volatile settlement currencies.",
        "Prioritize carrier allocation on the top gross-profit destination corridors.",
    ]
    return summary, recs, "deterministic-fallback"


def _split_summary(text, model_name):
    if "RECOMMENDATIONS:" in text:
        s_part, r_part = text.split("RECOMMENDATIONS:", 1)
    else:
        s_part, r_part = text, ""
    summary = re.sub(r"\s+", " ", s_part).strip()
    recs = [re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", ln).strip() for ln in r_part.splitlines() if ln.strip()]
    if not recs:
        recs = [
            "Tighten carrier SLA monitoring on late corridors.",
            "Hedge FX exposure across high-volume origin ports.",
            "Reinvest capacity into highest-margin export destinations.",
        ]
    return summary, recs[:3], model_name


def build_ppt(filename, insights, summary, recs):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    navy = RGBColor(20, 33, 61)
    teal = RGBColor(15, 118, 110)

    s1 = prs.slides.add_slide(blank)
    tf1 = s1.shapes.add_textbox(Inches(1), Inches(2.2), Inches(11.3), Inches(3)).text_frame
    tf1.word_wrap = True
    p1 = tf1.paragraphs[0]
    p1.text = "CIA AI Data Platform - Executive Report"
    p1.font.size = Pt(34)
    p1.font.bold = True
    p1.font.color.rgb = navy
    p2 = tf1.add_paragraph()
    p2.text = f"\nDataset: {filename}"
    p2.font.size = Pt(20)
    p2.font.color.rgb = teal

    for idx, item in enumerate(insights[:5], start=1):
        slide = prs.slides.add_slide(blank)
        tf = slide.shapes.add_textbox(Inches(0.8), Inches(0.8), Inches(11.7), Inches(5.8)).text_frame
        tf.word_wrap = True
        h = tf.paragraphs[0]
        h.text = f"Insight {idx}: {item['title']}"
        h.font.size = Pt(28)
        h.font.bold = True
        h.font.color.rgb = navy
        m = tf.add_paragraph()
        m.text = f"\n{item['metric']}"
        m.font.size = Pt(22)
        m.font.bold = True
        m.font.color.rgb = teal
        for pt in item["points"]:
            bp = tf.add_paragraph()
            bp.text = f"\n- {pt}"
            bp.font.size = Pt(18)

    s7 = prs.slides.add_slide(blank)
    tf7 = s7.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11.7), Inches(6.3)).text_frame
    tf7.word_wrap = True
    h7 = tf7.paragraphs[0]
    h7.text = "Executive Summary & Business Recommendations"
    h7.font.size = Pt(26)
    h7.font.bold = True
    h7.font.color.rgb = navy
    sp = tf7.add_paragraph()
    sp.text = f"\n{summary or 'No summary generated.'}\n"
    sp.font.size = Pt(14)
    for i, r in enumerate(recs, start=1):
        rp = tf7.add_paragraph()
        rp.text = f"{i}. {r}"
        rp.font.size = Pt(15)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _create_session(raw_bytes, filename):
    df = pd.read_csv(io.BytesIO(raw_bytes))
    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        raise ValueError("CSV has 0 rows.")
    sid = str(uuid.uuid4())[:8]
    insights = build_eda_insights(df, filename)
    sessions[sid] = {
        "filename": filename,
        "df": df,
        "rows": len(df),
        "cols": len(df.columns),
        "columns": list(df.columns[:12]),
        "insights": insights,
        "summary": "",
        "recommendations": [],
    }
    return sid, sessions[sid]


def _ensure_default_session():
    if sessions:
        sid = next(iter(sessions))
        return sid, sessions[sid]
    repo_csv = BASE_DIR.parent / "da_b2b_orders.csv"
    if repo_csv.is_file():
        return _create_session(repo_csv.read_bytes(), repo_csv.name)
    return _create_session(SAMPLE_CSV_BYTES, "sample_indian_orders.csv")


HTML_UI = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>W8D5 - CIA AI Data Platform</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body { font-family: Arial, sans-serif; max-width: 1100px; margin: 24px auto; padding: 0 16px; background: #f8fafc; color: #1e293b; }
    .card { background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 16px; margin-bottom: 16px; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    .insights { display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin-top: 10px; }
    .box { background: #f1f5f9; border-radius: 6px; padding: 10px; font-size: 13px; }
    button { padding: 8px 14px; background: #0f766e; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-weight: bold; }
    button.alt { background: #1e293b; }
    input[type=text] { padding: 8px; width: 65%; border: 1px solid #94a3b8; border-radius: 5px; }
    @media (max-width: 900px) { .grid, .insights { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <h2>W8D5: CIA AI Data Platform (Full Demo)</h2>
  <p>API Docs: <a href="/docs">/docs</a> | ReDoc: <a href="/redoc">/redoc</a> | Health: <a href="/health">/health</a></p>

  <div class="card">
    <h3>1. CSV Upload &amp; Auto EDA</h3>
    <input type="file" id="csvFile" accept=".csv" />
    <button onclick="uploadCsv()">Upload CSV</button>
    <button class="alt" onclick="loadSample()">Load Sample Dataset</button>
    <p id="sessInfo">Loading sample dataset...</p>
    <div id="insightCards" class="insights"></div>
  </div>

  <div class="grid">
    <div class="card">
      <h3>2. Natural Language Query + Chart.js</h3>
      <input type="text" id="qInput" value="Top countries by gross profit" />
      <button onclick="runQuery()">Run Query</button>
      <p id="qAnswer"></p>
      <div style="height: 270px;"><canvas id="chartCanvas"></canvas></div>
    </div>

    <div class="card">
      <h3>3. AI Executive Summary &amp; 7-Slide PPTX</h3>
      <button onclick="genSummary()">Generate Summary</button>
      <button class="alt" onclick="downloadPpt()">Download PPTX</button>
      <p id="sumMeta" style="font-size: 12px; color: #475569;"></p>
      <p id="sumText"></p>
      <ol id="recList"></ol>
    </div>
  </div>

  <script>
    let sid = null;
    let chart = null;

    function renderInsights(list) {
      const box = document.getElementById("insightCards");
      box.innerHTML = list.map(i =>
        `<div class="box"><strong>${i.title}</strong><div>${i.metric}</div></div>`
      ).join("");
    }

    async function loadSample() {
      const r = await fetch("/api/load-sample", { method: "POST" });
      const d = await r.json();
      sid = d.session_id;
      document.getElementById("sessInfo").textContent = "Active: " + d.filename + " (" + d.rows + " rows x " + d.cols + " cols, session " + sid + ")";
      renderInsights(d.insights || []);
    }

    async function uploadCsv() {
      const f = document.getElementById("csvFile").files[0];
      if (!f) return alert("Select a .csv file first.");
      const fd = new FormData();
      fd.append("file", f);
      const r = await fetch("/api/upload-csv", { method: "POST", body: fd });
      const d = await r.json();
      if (!r.ok) return alert(d.detail || "Upload failed");
      sid = d.session_id;
      document.getElementById("sessInfo").textContent = "Uploaded: " + d.filename + " (" + d.rows + " rows x " + d.cols + " cols, session " + sid + ")";
      renderInsights(d.insights || []);
    }

    async function runQuery() {
      if (!sid) await loadSample();
      const q = document.getElementById("qInput").value;
      const r = await fetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sid, question: q })
      });
      const d = await r.json();
      if (!r.ok) return alert(d.detail || "Query failed");
      document.getElementById("qAnswer").textContent = d.answer;
      const ctx = document.getElementById("chartCanvas").getContext("2d");
      if (chart) chart.destroy();
      chart = new Chart(ctx, {
        type: d.chart_type,
        data: { labels: d.labels, datasets: [{ label: q, data: d.values, backgroundColor: "#0f766e" }] },
        options: { responsive: true, maintainAspectRatio: false }
      });
    }

    async function genSummary() {
      if (!sid) await loadSample();
      const r = await fetch("/api/summary", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sid })
      });
      const d = await r.json();
      if (!r.ok) return alert(d.detail || "Summary failed");
      document.getElementById("sumMeta").textContent = "Model: " + d.model + " | Words: " + d.word_count;
      document.getElementById("sumText").textContent = d.summary;
      document.getElementById("recList").innerHTML = d.recommendations.map(x => "<li>" + x + "</li>").join("");
    }

    function downloadPpt() {
      if (!sid) return alert("Load or upload a CSV first.");
      window.location.href = "/api/export-ppt/" + sid;
    }

    window.addEventListener("load", loadSample);
  </script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse, tags=["Frontend"])
def home():
    return HTML_UI


@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "version": "1.0.0", "active_sessions": len(sessions)}


@app.post("/api/load-sample", tags=["CSV & EDA"])
def load_sample():
    sid, sess = _ensure_default_session()
    return {
        "session_id": sid,
        "filename": sess["filename"],
        "rows": sess["rows"],
        "cols": sess["cols"],
        "columns": sess["columns"],
        "insights": sess["insights"],
    }


@app.post("/api/upload-csv", tags=["CSV & EDA"])
async def upload_csv(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")
    raw = await file.read()
    if not raw.strip():
        raise HTTPException(status_code=400, detail="Uploaded CSV is empty.")
    try:
        sid, sess = _create_session(raw, Path(file.filename).name)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV: {exc}") from exc
    return {
        "session_id": sid,
        "filename": sess["filename"],
        "rows": sess["rows"],
        "cols": sess["cols"],
        "columns": sess["columns"],
        "insights": sess["insights"],
    }


@app.post("/api/query", tags=["Analytics"])
def query_dataset(req: QueryRequest):
    sess = sessions.get(req.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    answer, chart_type, labels, values = run_nl_query(sess["df"], req.question)
    return {
        "session_id": req.session_id,
        "question": req.question,
        "answer": answer,
        "chart_type": chart_type,
        "labels": labels,
        "values": values,
    }


@app.post("/api/summary", tags=["AI Summary"])
def summarize_dataset(req: SummaryRequest):
    sess = sessions.get(req.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    summary, recs, model_used = generate_summary_and_recs(sess["insights"], sess["filename"])
    sess["summary"] = summary
    sess["recommendations"] = recs
    return {
        "session_id": req.session_id,
        "model": model_used,
        "word_count": len(summary.split()),
        "summary": summary,
        "recommendations": recs,
    }


@app.get("/api/export-ppt/{session_id}", tags=["Export"])
def export_ppt(session_id: str):
    sess = sessions.get(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    ppt_bytes = build_ppt(sess["filename"], sess["insights"], sess["summary"], sess["recommendations"])
    out_name = f"{Path(sess['filename']).stem}_report.pptx"
    return Response(
        content=ppt_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{out_name}"'},
    )
