# Zippto Night Owl — Are Late-Night Orders Making or Losing Money?

**Decision in one line:** Keep Night Owl, **end the ₹25 free-delivery waiver immediately** (its +14.85% lift decayed to **−0.03% by Week 16**, burning **₹198.51 per incremental order**), retire flat `NIGHT15`, keep 4 stores in **Bengaluru & Mumbai** at ₹25 fee, and pilot consolidating **Gurugram & Hyderabad from 4 → 2 night hubs**.

| Deliverable | Link / Location |
|---|---|
| **PDF Report + 1-Page CFO Memo** | [`outputs/Zippto_Night_Owl_Report.pdf`](outputs/Zippto_Night_Owl_Report.pdf) *(Page 1 = exact 1-page CFO Memo)* |
| **1-Page CFO Memo (Markdown)** | [`docs/cfo_memo.md`](docs/cfo_memo.md) |
| **12 Business Questions + SQL** | [`outputs/answers_12q.md`](outputs/answers_12q.md) & [`sql/05_twelve_questions.sql`](sql/05_twelve_questions.sql) |
| **Executed Summary Notebook** | [`notebooks/zippto_night_owl_walkthrough.ipynb`](notebooks/zippto_night_owl_walkthrough.ipynb) |
| **Live Public Dashboard** | `app/streamlit_app.py` *(add your deployed Streamlit Community Cloud URL here after deploy!)* |
| **AI Judgment Log (M7)** | [`docs/ai_judgment.md`](docs/ai_judgment.md) |
| **Submission & Deploy Checklist** | [`docs/submission_checklist.md`](docs/submission_checklist.md) |

---

## Headline Numbers (Verified: DuckDB SQL == Independent Pandas)

| # | Question | Verified Answer |
|---|---|---|
| Q1 | Delivered orders (all 16 weeks) | **316,981** |
| Q2 | Net GMV by city since launch | #1 Bengaluru **₹32.12M** · #2 Mumbai **₹29.16M** · #3 Gurugram **₹17.02M** · #4 Hyderabad **₹16.82M** |
| Q3 | Night order share since launch | **16.89%** (29,343 of 173,726) |
| Q4 | AOV (GMV) | Night **₹475.08** vs Day **₹575.30** |
| Q5 | On-time % | Night **80.31%** (15m SLA) vs Day **66.58%** (10m SLA) |
| Q6 | Contribution Margin / order | Night **−₹21.52** vs Day **+₹97.17** |
| Q7 | Worst city CM / night order | **Hyderabad** (**−₹52.14/order**, total −₹263,896) |
| Q8 | Night repeat rate (≥2 orders) | **85.72%** (7,687 / 8,968 night customers) |
| Q9 | Refund rate (% GMV) | Night **2.72%** vs Day **1.81%** |
| Q10 | Duplicate rows removed | **3,702** `order_id` dupes (1,133 exact-raw + 2,569 cross-system/casing; 3,685 non-test) |
| Q11 | Raw UTC-stamped rows | **102,224** (30.04%, all `legacy_pos`) |
| Q12 | Experiment ITT night orders/user | Free **0.7467** vs Control **0.6501** (**+14.85% lift**, decaying to **−0.03% in W16**) |

---

## Architecture: Bronze → Silver → Gold (Lean Kimball Star Schema)

```text
dataset/ (7 untouched raw files, 340,249 order rows)
   └─► sql/01_bronze_load.sql     ──► bronze.* (raw VARCHAR timestamps preserved!)
   └─► sql/02_silver_clean.sql    ──► silver.* (city_map, UTC→IST, dedupe order_id, drop test, isolate -R refunds)
   └─► sql/03_gold_star_schema.sql──► gold.fact_orders (14 atomic cols!)
                                      gold.fact_store_nights (896 spine incl. 0-order nights!)
                                      gold.dim_{customers, stores, riders, date, hour_cost, cost_params}
                                      gold.vw_orders_analytics (dynamic unit economics!)
   └─► sql/04_qa_checks.sql       ──► 20/20 PASS automated QA gate
```

**Why this matters:**
- **UTC → IST happens BEFORE deduplication**, catching **3.3× more duplicates** (`3,702` vs `1,133` exact-row).
- **Refund `-R` rows carry an exact +6.0h lag**, so attributing refunds to their parent order prevents **4,303 day/night flips** and **1,461 fake pre-launch night refunds**.
- **Lean `fact_orders` (14 atomic cols, zero derived margins)** avoids stale data: changing `dim_cost_params` updates every metric dynamically.

---

## How to Reproduce From Scratch

```bash
pip install -r requirements.txt

# 1. Build DuckDB warehouse + run 20/20 QA gate + export Parquet cache
python src/build_pipeline.py

# 2. Verify DuckDB SQL vs independent pure-Pandas recomputation (Q1..Q12)
python -m pytest tests/test_pipeline.py -v

# 3. Run unit economics, experiment stats, DiD spillover & 4-week forecast
python src/run_analytics.py

# 4. Generate 9 publication charts + 14-page PDF report (Page 1 = 1-page CFO Memo)
python src/make_charts.py
python src/build_report_pdf.py

# 5. Launch dashboard locally
streamlit run app/streamlit_app.py
```

---

## Project Structure

- `dataset/` — Original v1.1 source files (read-only)
- `data/processed/` — Compact ZSTD Parquet cache (13.2 MB) for fast Streamlit Cloud boot
- `sql/01..08_*.sql` — Modular Medallion ETL, QA assertions, Q1–Q12, unit economics, experiment & bonus queries
- `src/` — Pipeline orchestrator, analytics/stats engine, chart renderer, PDF builder, notebook builder
- `app/streamlit_app.py` — Interactive dashboard (City → Store → Store-Night drill-down, What-If sliders, safe SQL "Ask the Data" chat)
- `tests/test_pipeline.py` — Automated integrity + DuckDB-vs-Pandas verification suite
- `outputs/` — `Zippto_Night_Owl_Report.pdf`, 9 PNG charts, `answers_12q.md`, `dq_audit.json`, `analytics_results.json`
- `docs/` — `cfo_memo.md`, `ai_judgment.md`, `submission_checklist.md`
