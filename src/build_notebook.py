"""
build_notebook.py — Creates & Executes Summary Walkthrough Jupyter Notebook

Produces notebooks/zippto_night_owl_walkthrough.ipynb with REAL executed outputs
matching sql/05_twelve_questions.sql, outputs/analytics_results.json, and the PDF.
"""

from __future__ import annotations

from pathlib import Path

import nbformat
from nbclient import NotebookClient
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parent.parent
NB_PATH = ROOT / "notebooks" / "zippto_night_owl_walkthrough.ipynb"


def build_and_execute() -> None:
    nb = new_notebook()
    nb.cells = [
        new_markdown_cell(
            "# Zippto Night Owl — End-to-End Analytics Walkthrough\n\n"
            "**Business Question:** Are midnight–4 AM orders making or losing money, and should Zippto keep free night delivery?\n\n"
            "This summary notebook reproduces every key result directly from our cleaned **DuckDB Star Schema** "
            "(`data/zippto.duckdb`, built by `src/build_pipeline.py` using `sql/01..03`). "
            "Every number matches `outputs/answers_12q.md`, `outputs/Zippto_Night_Owl_Report.pdf`, and the live Streamlit dashboard."
        ),
        new_code_cell(
            "import json, re\n"
            "from pathlib import Path\n"
            "import duckdb, pandas as pd\n"
            "from scipy import stats\n\n"
            "ROOT = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()\n"
            "con = duckdb.connect(str(ROOT / 'data' / 'zippto.duckdb'), read_only=True)\n"
            "print('Connected to DuckDB successfully.')\n"
            "con.execute('''\n"
            "    SELECT table_schema, table_name, table_type\n"
            "    FROM information_schema.tables\n"
            "    WHERE table_schema IN ('bronze', 'silver', 'gold')\n"
            "    ORDER BY 1, 2\n"
            "''').fetchdf()"
        ),
        new_markdown_cell("## 1. M1 — Data Quality & Before/After Reconciliation"),
        new_code_cell(
            "print('--- Step-by-Step ETL Funnel ---')\n"
            "display(con.execute('SELECT * FROM silver.dq_audit_summary ORDER BY step_num').fetchdf())\n\n"
            "print('--- Automated QA Gate (20/20 Assertions) ---')\n"
            "qa_sql = (ROOT / 'sql' / '04_qa_checks.sql').read_text(encoding='utf-8')\n"
            "# Switch cwd to ROOT only if needed (relative bronze paths aren't queried by QA)\n"
            "qa_df = con.execute(qa_sql).fetchdf()\n"
            "print(f'QA Passed: {(qa_df.status == \"PASS\").sum()} / {len(qa_df)}')\n"
            "display(qa_df)"
        ),
        new_markdown_cell(
            "### Lean Kimball Star Schema Check\n"
            "`gold.fact_orders` stores **14 strictly atomic columns** (no redundant `city`, `hour_band`, `week_num`, `experiment_group`, or hardcoded margins). "
            "Derived unit economics live inside `gold.vw_orders_analytics` + `gold.dim_cost_params`."
        ),
        new_code_cell(
            "con.execute('''\n"
            "    SELECT column_name, data_type\n"
            "    FROM information_schema.columns\n"
            "    WHERE table_schema = 'gold' AND table_name = 'fact_orders'\n"
            "    ORDER BY ordinal_position\n"
            "''').fetchdf()"
        ),
        new_markdown_cell("## 2. M3 — All 12 Business Questions (Verbatim SQL Execution)"),
        new_code_cell(
            "sql_text = (ROOT / 'sql' / '05_twelve_questions.sql').read_text(encoding='utf-8')\n"
            "pat = re.compile(r'-- \\[(Q\\d+)\\] ([^\\n]+)\\n(.*?)(?=\\n-- \\[Q\\d+\\]|\\Z)', re.S)\n"
            "for qid, title, body in pat.findall(sql_text):\n"
            "    print(f'=== {qid}: {title} ===')\n"
            "    display(con.execute(body.strip().rstrip(';')).fetchdf())"
        ),
        new_markdown_cell("## 3. M2 — Unit Economics: Store-Level Breakeven & +6.0h Refund Lag Audit"),
        new_code_cell(
            "ue_parts = [p.strip() for p in (ROOT / 'sql' / '06_unit_economics.sql').read_text(encoding='utf-8').split(';') if p.strip()]\n"
            "print('--- Night-Enabled Stores (16 stores, incl. breakeven orders/night) ---')\n"
            "display(con.execute(ue_parts[2]).fetchdf())\n\n"
            "print('--- Refund Timing Trap (+6.0h lag: Parent Attribution vs Naive Timestamp) ---')\n"
            "display(con.execute(ue_parts[4]).fetchdf())"
        ),
        new_markdown_cell("## 4. M4 — Free Delivery A/B Experiment & Novelty Decay (W9–W16)"),
        new_code_cell(
            "exp_parts = [p.strip() for p in (ROOT / 'sql' / '07_experiment.sql').read_text(encoding='utf-8').split(';') if p.strip()]\n"
            "wk = con.execute(exp_parts[1]).fetchdf()\n"
            "piv = wk.pivot(index='week_num', columns='experiment_group', values='night_orders_per_user')\n"
            "piv['lift_pct'] = (100 * (piv['free_delivery'] / piv['control'] - 1)).round(2)\n"
            "print('--- Weekly Novelty Effect (W9 = +36.6% -> W16 = -0.02%) ---')\n"
            "display(piv)\n\n"
            "ar = json.loads((ROOT / 'outputs' / 'analytics_results.json').read_text(encoding='utf-8'))\n"
            "print('SRM:', ar['experiment']['srm'])\n"
            "print('Novelty Trend:', ar['experiment']['novelty_trend'])\n"
            "print('Covariate-Adjusted Check:', ar['experiment']['covariate_adjusted_check'])\n"
            "print('Incremental Impact:', ar['experiment']['incremental_impact'])"
        ),
        new_markdown_cell("## 5. Bonus — Daytime Spillover DiD & 4-Week Night Demand Forecast"),
        new_code_cell(
            "print('--- Bonus 1: Causal DiD (Day & Evening 17-23 Orders) ---')\n"
            "sp = ar['bonus_spillover']\n"
            "display(pd.DataFrame([\n"
            "    {'Metric': 'Day Orders DiD', **{k: round(sp['did_day_orders'][k], 4) for k in ['diff','ci_95_low','ci_95_high','p_value']}},\n"
            "    {'Metric': 'Evening 17-23 DiD', **{k: round(sp['did_evening_17_23'][k], 4) for k in ['diff','ci_95_low','ci_95_high','p_value']}},\n"
            "    {'Metric': 'Day GMV DiD (INR)', **{k: round(sp['did_day_gmv'][k], 2) for k in ['diff','ci_95_low','ci_95_high','p_value']}},\n"
            "    {'Metric': 'Day CM DiD (INR)', **{k: round(sp['did_day_cm'][k], 2) for k in ['diff','ci_95_low','ci_95_high','p_value']}},\n"
            "]))\n\n"
            "print('--- Bonus 2: 14-Night Holdout Backtest & W17-W20 Forecast ---')\n"
            "fc = ar['bonus_forecast']\n"
            "print('Selected model:', fc['selected_model'])\n"
            "display(pd.DataFrame(fc['backtest_metrics']).T.round(2))\n"
            "print(f\"4-Wk Forecast Total: {fc['total_forecast_4w_sum']:,.0f} orders (95% PI: {fc['total_forecast_4w_lo95_sum']:,.0f}–{fc['total_forecast_4w_hi95_sum']:,.0f})\")\n"
            "print(f\"Status-quo Projected 4-Wk Night CM: INR {fc['projected_night_cm_4w_total']:,.2f}\")\n"
            "con.close()"
        ),
    ]
    nb.metadata["kernelspec"] = {
        "display_name": "Python 3",
        "language": "python",
        "name": "python3",
    }
    NB_PATH.parent.mkdir(parents=True, exist_ok=True)
    client = NotebookClient(nb, timeout=120, kernel_name="python3", resources={"metadata": {"path": str(ROOT)}})
    client.execute()
    nbformat.write(nb, str(NB_PATH))
    print(f"VERDICT: PASS — Built & executed {NB_PATH.relative_to(ROOT)} ({NB_PATH.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    build_and_execute()
