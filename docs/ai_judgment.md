# AI Judgment & Verification Log (M7)

This log documents **specifically and honestly** how AI assisted this build, how every output was independently verified, and **real mistakes caught & fixed** during the session.

## 1. Where AI Helped
- **Rapid raw data profiling:** Scanned 340,249 rows across 7 files in seconds, surfacing all 13 city spellings, the UTC/IST mix across `legacy_pos` (102,224 rows), cross-system non-exact duplicates (3,702 vs 1,133 exact), QA test orders (917 raw), and the **+6.0-hour refund timestamp lag**.
- **Pipeline & analytics scaffolding:** Authored the modular Bronze → Silver → Gold DuckDB SQL scripts (`sql/01..08`), 20-assertion QA gate (`sql/04_qa_checks.sql`), statistical suite (SRM, Welch `t`, z-test, Mann-Whitney, bootstrap 95% CIs, novelty trend OLS, DiD, Holt-Winters/SARIMAX backtest), 9 Matplotlib charts, ReportLab PDF, and Streamlit dashboard.

## 2. How We Verified AI Outputs
- **Independent dual-engine cross-check (`tests/test_pipeline.py`):** Recomputed all 12 business questions in **pure Pandas directly from raw CSV/JSON** and asserted `< 0.01` difference vs DuckDB SQL (`pytest`: **3/3 passed**).
- **Automated SQL QA gate (`sql/04_qa_checks.sql`):** Verified exact row reconciliation (`340,249 = 340,249`), zero orphan FKs across all 5 dimensions, zero cross-dim city mismatches, `896` store-nights (`₹2,060,800`), exact refund sum (`₹3,374,553.45`), and zero domain violations (**20/20 PASS**).
- **Timezone & statistical sanity checks:** Plotted `app` vs `legacy_pos` hourly curves before and after `+05:30` conversion (hour 0: `0.54%` raw UTC → `4.05%` IST vs `3.99%` `app`); ran covariate-adjusted OLS when `pre_any_order_rate` showed `p = 0.0017`.
- **Visual inspection:** Inspected rendered PNG charts (catching label overlaps and negative sign formatting) and enforced an automated `AuditedDoc` page-layout assertion inside `build_report_pdf.py` so the CFO memo fits strictly on Page 1.

## 3. Real Places AI Was Wrong (Caught & Corrected)
1. **Bloated Star Schema draft (caught in human design review):**  
   AI's initial `gold.fact_orders` design had **25 columns** — duplicating dimension attributes (`city`, `hour_band`, `is_night`, `week_num`, `is_post_launch`, `experiment_group`) and baking derived economics (`net_revenue`, `contribution_margin`) into the physical fact table, while **omitting the atomic SLA facts (`promised_minutes`, `delivered_minutes`)**. Refactored to **14 strictly atomic columns** + `gold.dim_cost_params` + dynamic semantic view `gold.vw_orders_analytics` (and dropped redundant `city` / `cost_per_order` from `fact_store_nights`).
2. **Pandas 3.0 index-alignment bug in forecasting (caught by runtime error):**  
   In `src/run_analytics.py` (`run_forecast`), AI called `pd.concat([pd.Series(x, index=tot.index), pd.get_dummies(tot.index.dayofweek)], axis=1)`. Because `pd.get_dummies` returned a `RangeIndex (0..55)` instead of `tot.index`, concatenation outer-joined into `NaN`s and raised `statsmodels.tools.sm_exceptions.MissingDataError`. Fixed explicitly with `dow.index = tot.index`.
3. **Assumed `_R` refund suffix before reading sample rows (caught in profiling):**  
   Initial regex checked `_[A-Z]+$` (underscore); actual `REFUNDED` rows use hyphen **`-R`** (`O0306630-R`) and carry an exact **+6.0-hour** timestamp lag (flipping 4,303 refunds between day and night if bucketed naively).
4. **PDF Page-1 overflow & chart label collisions (caught by self-audit):**  
   First PDF build spilled the 1-page CFO memo onto Page 2 (13 pages total), and 4 charts had minor annotation/title collisions (`+2,569 missed` label, `45.0` touching dashed line, Bonus 1/2 titles colliding, `₹-632K` minus placement). Tightened vertical layout with `AuditedDoc` assertions and re-inspected the re-rendered charts.
5. **Streamlit dark-mode contrast & chat button mismatch (caught by live browser QA):**  
   Live browser screenshot showed CSS forced light KPI card backgrounds (`#F8FAFC`) without dark text color — making metric values nearly invisible in dark mode — and clicking `"Which city has the worst night margin?"` hit the fallback because the matcher checked `"worst city"` literally. Fixed with `.streamlit/config.toml` (`base = "light"`), explicit `#0F172A` text colors, concise pills/headers, and expanded intent patterns (re-verified **5/5** buttons + clean screenshot).
6. **Premature SQL rounding, global vs city counterfactual scaling & misleading `+` delta signs (caught in forensic re-audit):**  
   `sql/07_experiment.sql` rounded `night_orders_per_user` to 5 decimals before computing `% lift`, shifting W16 lift slightly (`−0.02%` vs exact `−0.03%`). Also upgraded counterfactual scaling from global (`42,000 / 20,902`) to **city-specific** control ratios, changed Tab 2 drill-down left-join origin to `store_nights` (never drops 0-order stores), labeled M1 in-place steps `102,359 rewritten` / `102,224 converted` (no misleading `+`), and unified `−₹` typography across all PDF tables, answers, and charts.
7. **Cramped initial PDF layout (caught in user review):**  
   First PDF squeezed Page 1 and wrapped a KPI card into stair-step heights. Redesigned into a spacious **14-page executive report** with `1.6 cm` margins, equal-height guttered KPI cards, larger leading, full-size charts, and added 16-store + W9–W16 novelty tables (verified with `AuditedDoc` assertions `[2, 4, 6, 8, 9, 10, 11]`).
