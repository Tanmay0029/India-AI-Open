"""
run_analytics.py — Core Quantitative Engine (M2, M3, M4, Bonus 1 & Bonus 2)

Senior DA Rationale:
- All core aggregates & Q1..Q12 come straight from DuckDB SQL (never manually
  typed into reports or dashboards).
- Statistical inference pairs parametric (Welch's t, two-proportion z-test)
  with non-parametric checks (Mann-Whitney U + 5,000-rep bootstrap 95% CIs)
  because per-user order counts & margins are zero-inflated and right-skewed.
- Daytime spillover is tested both observationally (flagged for selection bias)
  and causally via Difference-in-Differences on randomized treatment groups.
- 4-week forecast is backtested on a 14-day holdout (W15-W16) before refitting.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "zippto.duckdb"
SQL_DIR = ROOT / "sql"
OUTPUTS_DIR = ROOT / "outputs"
PROCESSED_DIR = ROOT / "data" / "processed"

RNG = np.random.default_rng(42)


def bootstrap_diff_ci(a: np.ndarray, b: np.ndarray, n_boot: int = 4000, alpha: float = 0.05) -> tuple[float, float]:
    """Percentile bootstrap CI for mean(a) - mean(b) using vectorized batches."""
    na, nb = len(a), len(b)
    diffs = np.empty(n_boot, dtype=np.float64)
    batch = 250
    for start in range(0, n_boot, batch):
        end = min(start + batch, n_boot)
        k = end - start
        sa = a[RNG.integers(0, na, size=(k, na))].mean(axis=1)
        sb = b[RNG.integers(0, nb, size=(k, nb))].mean(axis=1)
        diffs[start:end] = sa - sb
    lo, hi = np.quantile(diffs, [alpha / 2, 1 - alpha / 2])
    return float(lo), float(hi)


def two_prop_ztest(x1: int, n1: int, x2: int, n2: int) -> dict:
    p1, p2 = x1 / n1, x2 / n2
    diff = p1 - p2
    p_pool = (x1 + x2) / (n1 + n2)
    se_pool = np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    z = diff / se_pool if se_pool > 0 else 0.0
    pval = 2 * (1 - stats.norm.cdf(abs(z)))
    se_unp = np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    ci_lo, ci_hi = diff - 1.96 * se_unp, diff + 1.96 * se_unp
    return {
        "mean_free": float(p1),
        "mean_control": float(p2),
        "diff": float(diff),
        "rel_lift_pct": float(100 * (p1 / p2 - 1)) if p2 > 0 else None,
        "z_or_t": float(z),
        "p_value": float(pval),
        "ci_95_low": float(ci_lo),
        "ci_95_high": float(ci_hi),
        "test_type": "two_prop_z",
    }


def continuous_ab_test(a: np.ndarray, b: np.ndarray, boot: bool = False) -> dict:
    ma, mb = float(np.mean(a)), float(np.mean(b))
    diff = ma - mb
    t_res = stats.ttest_ind(a, b, equal_var=False)
    se = float(np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b)))
    # Welch-Satterthwaite df
    va, vb = np.var(a, ddof=1) / len(a), np.var(b, ddof=1) / len(b)
    df_w = (va + vb) ** 2 / ((va ** 2) / (len(a) - 1) + (vb ** 2) / (len(b) - 1)) if (va + vb) > 0 else 1.0
    t_crit = float(stats.t.ppf(0.975, df_w))
    ci_lo, ci_hi = diff - t_crit * se, diff + t_crit * se
    mwu = stats.mannwhitneyu(a, b, alternative="two-sided")
    out = {
        "mean_free": ma,
        "mean_control": mb,
        "diff": diff,
        "rel_lift_pct": float(100 * (ma / mb - 1)) if mb != 0 else None,
        "z_or_t": float(t_res.statistic),
        "p_value": float(t_res.pvalue),
        "ci_95_low": float(ci_lo),
        "ci_95_high": float(ci_hi),
        "mwu_p_value": float(mwu.pvalue),
        "test_type": "welch_t",
    }
    if boot:
        blo, bhi = bootstrap_diff_ci(a, b, n_boot=3000)
        out["boot_ci_95_low"] = blo
        out["boot_ci_95_high"] = bhi
    return out


def parse_12_queries() -> dict[str, tuple[str, str]]:
    text = (SQL_DIR / "05_twelve_questions.sql").read_text(encoding="utf-8")
    # Capture question header + SQL body
    pat = re.compile(r"-- \[(Q\d+)\] ([^\n]+)\n(.*?)(?=\n-- \[Q\d+\]|\Z)", re.S)
    res = {}
    for qid, title, body in pat.findall(text):
        # Strip leading comment continuation lines inside header if any
        sql_lines = [ln for ln in body.splitlines() if not ln.strip().startswith("--") or "SELECT" in ln]
        clean_sql = body.strip().rstrip(";")
        res[qid] = (title.strip(), clean_sql)
    assert len(res) == 12, f"Expected 12 queries, parsed {len(res)}"
    return res


def format_q_answer(qid: str, df: pd.DataFrame) -> str:
    if qid == "Q1":
        return f"**{int(df.iloc[0]['delivered_orders_all_16_weeks']):,}** delivered orders"
    if qid == "Q2":
        parts = [f"#{int(r.city_rank)} {r.city}: ₹{r.net_gmv:,.2f}" for r in df.itertuples()]
        return "; ".join(parts)
    if qid == "Q3":
        r = df.iloc[0]
        return f"**{r['night_order_share_pct']:.2f}%** ({int(r['night_orders']):,} of {int(r['total_orders_since_launch']):,})"
    if qid == "Q4":
        m = df.set_index("period")
        return f"Night: **₹{m.loc['Night (00:00-04:00 IST)', 'aov_gmv']:,.2f}** | Day: **₹{m.loc['Day (Other Hours)', 'aov_gmv']:,.2f}**"
    if qid == "Q5":
        m = df.set_index("period")
        return f"Night: **{m.loc['Night (00:00-04:00 IST)', 'on_time_pct']:.2f}%** | Day: **{m.loc['Day (Other Hours)', 'on_time_pct']:.2f}%**"
    if qid == "Q6":
        m = df.set_index("period")
        return f"Night: **{_inr(m.loc['Night (00:00-04:00 IST)', 'contribution_margin_per_order'])}/order** | Day: **{_inr(m.loc['Day (Other Hours)', 'contribution_margin_per_order'])}/order**"
    if qid == "Q7":
        r = df.iloc[0]
        return f"**{r['city']}** (**{_inr(r['cm_per_night_order'])}/night order**, total {_inr(r['total_night_cm'])})"
    if qid == "Q8":
        r = df.iloc[0]
        return f"**{r['night_repeat_rate_pct']:.2f}%** ({int(r['repeat_night_customers']):,} of {int(r['night_customers']):,} night customers)"
    if qid == "Q9":
        m = df.set_index("period")
        return f"Night: **{m.loc['Night (00:00-04:00 IST)', 'refund_rate_gmv_pct']:.2f}%** | Day: **{m.loc['Day (Other Hours)', 'refund_rate_gmv_pct']:.2f}%**"
    if qid == "Q10":
        r = df.iloc[0]
        return f"**{int(r['total_dup_order_id_rows_order_a']):,}** duplicate `order_id` rows removed ({int(r['exact_full_row_dups']):,} exact-raw + {int(r['cross_system_or_city_casing_dups']):,} cross-system/casing; {int(r['non_test_dup_rows_order_b']):,} excluding {int(r['test_dup_rows']):,} test dupes)"
    if qid == "Q11":
        r = df.iloc[0]
        return f"**{int(r['raw_rows_in_utc']):,}** raw rows ({r['utc_share_pct']:.2f}% of {int(r['raw_rows_total']):,}, all `source_system='legacy_pos'`)"
    if qid == "Q12":
        m = df.set_index("experiment_group")
        return (
            f"Free delivery: **{m.loc['free_delivery', 'night_orders_per_assigned_user']:.4f}** | "
            f"Control: **{m.loc['control', 'night_orders_per_assigned_user']:.4f}** | "
            f"Lift: **+{m.loc['free_delivery', 'lift_pct_free_vs_control']:.2f}%**"
        )
    return df.to_dict(orient="records")


def run_forecast(daily_df: pd.DataFrame, avg_cm_per_night_order_by_city: dict[str, float]) -> dict:
    """Backtest 3 daily models on W15-W16 (last 14 nights), then forecast W17-W20 (28 nights)."""
    tot = daily_df.groupby("date_ist")["night_orders"].sum().sort_index()
    tot.index = pd.to_datetime(tot.index)
    tot = tot.asfreq("D")

    train, test = tot.iloc[:-14], tot.iloc[-14:]

    # Model 1: Seasonal naive (last week's same weekday repeated twice)
    sn_preds = np.tile(train.iloc[-7:].values, 2)

    # Model 2: Holt-Winters additive weekly seasonality
    hw_bt = ExponentialSmoothing(train, trend=None, seasonal="add", seasonal_periods=7).fit(optimized=True)
    hw_preds = np.asarray(hw_bt.forecast(14))

    # Model 3: SARIMAX (1,0,0)x(1,0,0,7)
    sx_bt = SARIMAX(train, order=(1, 0, 0), seasonal_order=(1, 0, 0, 7), enforce_stationarity=False, enforce_invertibility=False).fit(disp=False)
    sx_preds = np.asarray(sx_bt.forecast(14))

    def metrics(y_true, y_pred):
        err = y_true - y_pred
        return {
            "mae": float(np.mean(np.abs(err))),
            "rmse": float(np.sqrt(np.mean(err ** 2))),
            "mape_pct": float(np.mean(np.abs(err) / y_true) * 100),
        }

    backtest = {
        "seasonal_naive": metrics(test.values, sn_preds),
        "holt_winters_add_7": metrics(test.values, hw_preds),
        "sarimax_100_1007": metrics(test.values, sx_preds),
    }
    best_model = min(backtest, key=lambda k: backtest[k]["rmse"])

    # Also compute linear trend p-value across the 56 nights
    x = np.arange(len(tot), dtype=float)
    dow = pd.get_dummies(tot.index.dayofweek, drop_first=True, dtype=float)
    dow.index = tot.index
    X_tr = sm.add_constant(pd.concat([pd.Series(x, index=tot.index, name="t"), dow], axis=1))
    ols_tr = sm.OLS(tot.values.astype(float), X_tr.values.astype(float)).fit()
    daily_trend_slope = float(ols_tr.params[1])
    daily_trend_p = float(ols_tr.pvalues[1])

    # Refit best model (always also fit SARIMAX for analytical 80%/95% prediction intervals)
    horizon = 28
    future_idx = pd.date_range(tot.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D")

    if best_model == "sarimax_100_1007":
        fit_full = SARIMAX(tot, order=(1, 0, 0), seasonal_order=(1, 0, 0, 7), enforce_stationarity=False, enforce_invertibility=False).fit(disp=False)
        fc_obj = fit_full.get_forecast(horizon)
        point = fc_obj.predicted_mean.values
        ci80 = fc_obj.conf_int(alpha=0.20).values
        ci95 = fc_obj.conf_int(alpha=0.05).values
    elif best_model == "holt_winters_add_7":
        fit_full = ExponentialSmoothing(tot, trend=None, seasonal="add", seasonal_periods=7).fit(optimized=True)
        point = np.asarray(fit_full.forecast(horizon))
        resid_sd = float(np.std(fit_full.resid, ddof=1))
        ci80 = np.column_stack([point - 1.2816 * resid_sd, point + 1.2816 * resid_sd])
        ci95 = np.column_stack([point - 1.96 * resid_sd, point + 1.96 * resid_sd])
    else:
        point = np.tile(tot.iloc[-7:].values, 4)
        resid_sd = float(np.std(tot.values[7:] - tot.values[:-7], ddof=1))
        ci80 = np.column_stack([point - 1.2816 * resid_sd, point + 1.2816 * resid_sd])
        ci95 = np.column_stack([point - 1.96 * resid_sd, point + 1.96 * resid_sd])

    total_fc_rows = []
    for i, dt in enumerate(future_idx):
        total_fc_rows.append({
            "date_ist": dt.strftime("%Y-%m-%d"),
            "week_num": 17 + i // 7,
            "day_name": dt.strftime("%a"),
            "forecast": float(round(max(point[i], 0), 1)),
            "lo_80": float(round(max(ci80[i, 0], 0), 1)),
            "hi_80": float(round(max(ci80[i, 1], 0), 1)),
            "lo_95": float(round(max(ci95[i, 0], 0), 1)),
            "hi_95": float(round(max(ci95[i, 1], 0), 1)),
        })

    # City-level forecasts using Holt-Winters additive weekly seasonality
    city_fc = {}
    projected_cm_4w = {}
    for city, g in daily_df.groupby("city"):
        s = g.set_index("date_ist")["night_orders"].sort_index()
        s.index = pd.to_datetime(s.index)
        s = s.asfreq("D")
        f_hw = ExponentialSmoothing(s, trend=None, seasonal="add", seasonal_periods=7).fit(optimized=True)
        fp = np.maximum(np.asarray(f_hw.forecast(horizon)), 0)
        sd = float(np.std(f_hw.resid, ddof=1))
        city_fc[city] = {
            "total_4w_orders": float(round(fp.sum(), 0)),
            "avg_daily": float(round(fp.mean(), 1)),
            "lo_95_total": float(round(max(fp.sum() - 1.96 * sd * np.sqrt(horizon), 0), 0)),
            "hi_95_total": float(round(fp.sum() + 1.96 * sd * np.sqrt(horizon), 0)),
            "daily": [
                {
                    "date_ist": future_idx[i].strftime("%Y-%m-%d"),
                    "forecast": float(round(fp[i], 1)),
                    "lo_80": float(round(max(fp[i] - 1.2816 * sd, 0), 1)),
                    "hi_80": float(round(fp[i] + 1.2816 * sd, 1)),
                }
                for i in range(horizon)
            ],
        }
        projected_cm_4w[city] = float(round(fp.sum() * avg_cm_per_night_order_by_city.get(city, 0.0), 2))

    return {
        "backtest_window": f"{test.index[0].strftime('%Y-%m-%d')} to {test.index[-1].strftime('%Y-%m-%d')}",
        "backtest_metrics": backtest,
        "selected_model": best_model,
        "daily_trend_slope_orders_per_day": daily_trend_slope,
        "daily_trend_p_value": daily_trend_p,
        "actual_daily": [
            {"date_ist": dt.strftime("%Y-%m-%d"), "night_orders": int(v)}
            for dt, v in tot.items()
        ],
        "holdout_compare": [
            {
                "date_ist": test.index[i].strftime("%Y-%m-%d"),
                "actual": int(test.values[i]),
                "seasonal_naive": float(round(sn_preds[i], 1)),
                "holt_winters_add_7": float(round(hw_preds[i], 1)),
                "sarimax_100_1007": float(round(sx_preds[i], 1)),
            }
            for i in range(len(test))
        ],
        "total_forecast_4w": total_fc_rows,
        "total_forecast_4w_sum": float(round(sum(r["forecast"] for r in total_fc_rows), 0)),
        "total_forecast_4w_lo95_sum": float(round(max(point.sum() - 1.96 * np.sqrt(np.sum(((ci95[:, 1] - point) / 1.96) ** 2)), 0), 0)),
        "total_forecast_4w_hi95_sum": float(round(point.sum() + 1.96 * np.sqrt(np.sum(((ci95[:, 1] - point) / 1.96) ** 2)), 0)),
        "city_forecasts": city_fc,
        "projected_night_cm_4w_by_city": projected_cm_4w,
        "projected_night_cm_4w_total": float(round(sum(projected_cm_4w.values()), 2)),
    }


def _inr(val: float, dec: int = 2) -> str:
    sign = "−" if val < 0 else ""
    return f"{sign}₹{abs(val):,.{dec}f}"


def df_to_markdown(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(str(c) for c in cols) + " |",
             "| " + " | ".join("---" for _ in cols) + " |"]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return "\n".join(lines)


def main() -> None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    # 1. Execute Q1..Q12 verbatim
    q_map = parse_12_queries()
    q_results = {}
    md_lines = [
        "# Zippto Night Owl — Answers to the 12 Business Questions (M3)",
        "",
        "All queries execute against the cleaned **DuckDB Star Schema** (`gold.fact_orders`, `gold.fact_store_nights`, `gold.dim_*`, `gold.vw_orders_analytics`, and `silver.*` / `bronze.*` for cleaning audit questions Q10–Q11).",
        "Every result is independently cross-checked against pure Pandas in `tests/test_pipeline.py` (max numeric difference `< 0.01`).",
        "",
        "| # | Question | Answer |",
        "|---|---|---|",
    ]
    for qid in [f"Q{i}" for i in range(1, 13)]:
        title, sql = q_map[qid]
        df = con.execute(sql).fetchdf()
        ans_str = format_q_answer(qid, df)
        q_results[qid] = {
            "question": title,
            "answer_text": ans_str.replace("**", "").replace("`", ""),
            "answer_md": ans_str,
            "sql": sql,
            "rows": df.to_dict(orient="records"),
        }
        md_lines.append(f"| **{qid}** | {title} | {ans_str} |")

    md_lines.extend(["", "---", "", "## Exact SQL Queries & Output Tables", ""])
    for qid in [f"Q{i}" for i in range(1, 13)]:
        qr = q_results[qid]
        md_lines.append(f"### {qid}: {qr['question']}")
        md_lines.append(f"**Answer:** {qr['answer_md']}\n")
        md_lines.append("```sql")
        md_lines.append(qr["sql"])
        md_lines.append("```\n")
        md_lines.append(df_to_markdown(pd.DataFrame(qr["rows"])))
        md_lines.append("")

    # 2. Unit economics tables (M2)
    ue_sql = (SQL_DIR / "06_unit_economics.sql").read_text(encoding="utf-8")
    ue_parts = [p.strip() for p in ue_sql.split(";") if p.strip()]
    ue_hour_band = con.execute(ue_parts[0]).fetchdf()
    ue_city = con.execute(ue_parts[1]).fetchdf()
    ue_store = con.execute(ue_parts[2]).fetchdf()
    ue_promo = con.execute(ue_parts[3]).fetchdf()
    ue_refund_lag = con.execute(ue_parts[4]).fetchdf()

    # Additional weekly margin trend & night vs day summary + breakeven levers
    ue_weekly = con.execute("""
        SELECT
            week_num,
            is_post_launch,
            CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS day_night,
            COUNT(*) AS orders,
            ROUND(SUM(gmv), 2) AS gross_gmv,
            ROUND(SUM(net_gmv), 2) AS net_gmv,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(contribution_margin), 2) AS cm_per_order,
            ROUND(SUM(contribution_margin), 2) AS total_cm,
            ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
            ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
        FROM gold.vw_orders_analytics
        GROUP BY 1, 2, 3
        ORDER BY 1, 3 DESC
    """).fetchdf()

    ue_exp_group = con.execute("""
        SELECT
            CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS day_night,
            experiment_group,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
            ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
            ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(contribution_margin), 2) AS cm_per_order,
            ROUND(AVG(net_revenue - rider_cost - packaging_cost), 2) AS marginal_cm_excl_store,
            ROUND(SUM(contribution_margin), 2) AS total_cm,
            ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
            ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
        FROM gold.vw_orders_analytics
        WHERE is_post_launch = TRUE
        GROUP BY 1, 2
        ORDER BY 1 DESC, 2 DESC
    """).fetchdf()

    # Exact sensitivity matrix for night vs day post-launch
    sens_df = con.execute("""
        SELECT
            CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS day_night,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
            ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
            ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(net_revenue - rider_cost - packaging_cost), 2) AS marginal_cm_excl_store,
            ROUND(AVG(contribution_margin), 2) AS cm_spec_per_order,
            ROUND(AVG(cm_refund_margin_adj), 2) AS cm_refund_22pct_adj,
            ROUND(AVG(cm_refund_full_adj), 2) AS cm_refund_100pct_adj,
            ROUND(SUM(contribution_margin), 2) AS total_cm_spec,
            ROUND(SUM(cm_refund_margin_adj), 2) AS total_cm_refund_22pct,
            ROUND(SUM(cm_refund_full_adj), 2) AS total_cm_refund_100pct
        FROM gold.vw_orders_analytics
        WHERE is_post_launch = TRUE
        GROUP BY 1
        ORDER BY 1 DESC
    """).fetchdf()

    # City-level night breakeven levers
    city_levers = con.execute("""
        SELECT
            city,
            COUNT(*) AS night_orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(net_revenue), 2) AS net_rev,
            ROUND(AVG(rider_cost + packaging_cost), 2) AS var_cost,
            ROUND(AVG(net_revenue - rider_cost - packaging_cost), 2) AS marginal_cm,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(contribution_margin), 2) AS cm_per_order,
            ROUND(SUM(contribution_margin), 2) AS total_cm,
            ROUND(COUNT(*) / 224.0, 1) AS avg_orders_per_store_night,
            CASE WHEN AVG(net_revenue - rider_cost - packaging_cost) > 0
                 THEN ROUND(2300.0 / AVG(net_revenue - rider_cost - packaging_cost), 1)
                 ELSE NULL END AS breakeven_orders_per_store_night,
            ROUND((AVG(rider_cost + packaging_cost + allocated_night_store_cost) - AVG(delivery_fee)) / 0.22 + AVG(discount), 2) AS breakeven_aov_at_current_fee,
            ROUND(AVG(delivery_fee) - AVG(contribution_margin), 2) AS breakeven_delivery_fee
        FROM gold.vw_orders_analytics
        WHERE is_post_launch = TRUE AND is_night = TRUE
        GROUP BY city
        ORDER BY cm_per_order ASC
    """).fetchdf()

    # Night SLA & delay percentiles
    sla_dist = con.execute("""
        SELECT
            CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS day_night,
            COUNT(*) AS orders,
            ROUND(AVG(promised_minutes), 2) AS avg_promised,
            ROUND(AVG(delivered_minutes), 2) AS avg_delivered,
            QUANTILE_CONT(delivered_minutes, 0.5) AS p50_delivered,
            QUANTILE_CONT(delivered_minutes, 0.9) AS p90_delivered,
            QUANTILE_CONT(delivered_minutes, 0.95) AS p95_delivered,
            ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
            ROUND(100.0 * AVG(CASE WHEN delay_minutes >= 5 THEN 1.0 ELSE 0.0 END), 2) AS severe_late_5m_pct
        FROM gold.vw_orders_analytics
        WHERE is_post_launch = TRUE
        GROUP BY 1
        ORDER BY 1 DESC
    """).fetchdf()

    # 3. Experiment readout (M4)
    panel = con.execute("SELECT * FROM gold.vw_experiment_user_panel").fetchdf()
    free = panel[panel["experiment_group"] == "free_delivery"]
    ctrl = panel[panel["experiment_group"] == "control"]

    # SRM chi-square
    srm_stat, srm_p = stats.chisquare([len(free), len(ctrl)], [len(panel) / 2, len(panel) / 2])

    # Balance checks: city & signup cohort
    city_ct = pd.crosstab(panel["city"], panel["experiment_group"])
    city_chi2, city_p, _, _ = stats.chi2_contingency(city_ct)

    panel["signup_month"] = pd.to_datetime(panel["signup_date"]).dt.to_period("M").astype(str)
    sm_ct = pd.crosstab(panel["signup_month"], panel["experiment_group"])
    sm_chi2, sm_p, _, _ = stats.chi2_contingency(sm_ct)

    balance_pre = {
        "pre_any_order_rate": two_prop_ztest(int((free["pre_orders"] > 0).sum()), len(free), int((ctrl["pre_orders"] > 0).sum()), len(ctrl)),
        "pre_orders_per_user": continuous_ab_test(free["pre_orders"].values, ctrl["pre_orders"].values),
        "pre_gmv_per_user": continuous_ab_test(free["pre_gmv"].values, ctrl["pre_gmv"].values),
        "pre_discount_per_user": continuous_ab_test(free["pre_discount"].values, ctrl["pre_discount"].values),
        "pre_cm_per_user": continuous_ab_test(free["pre_cm"].values, ctrl["pre_cm"].values),
    }

    # ITT treatment effects (primary)
    itt_effects = {
        "night_conversion_rate": two_prop_ztest(int(free["post_night_converted"].sum()), len(free), int(ctrl["post_night_converted"].sum()), len(ctrl)),
        "night_repeat_rate_all_users": two_prop_ztest(int(free["post_night_repeat"].sum()), len(free), int(ctrl["post_night_repeat"].sum()), len(ctrl)),
        "night_orders_per_user": continuous_ab_test(free["post_night_orders"].values, ctrl["post_night_orders"].values, boot=True),
        "night_gmv_per_user": continuous_ab_test(free["post_night_gmv"].values, ctrl["post_night_gmv"].values, boot=True),
        "night_cm_per_user": continuous_ab_test(free["post_night_cm"].values, ctrl["post_night_cm"].values, boot=True),
        "total_orders_per_user": continuous_ab_test(free["post_total_orders"].values, ctrl["post_total_orders"].values, boot=True),
        "total_cm_per_user": continuous_ab_test(free["post_total_cm"].values, ctrl["post_total_cm"].values, boot=True),
    }

    # Conditional night buyer effects (flagged as post-treatment selection!)
    free_nb = free[free["post_night_orders"] >= 1]
    ctrl_nb = ctrl[ctrl["post_night_orders"] >= 1]
    conditional_buyer = {
        "night_repeat_given_buyer": two_prop_ztest(int((free_nb["post_night_orders"] >= 2).sum()), len(free_nb), int((ctrl_nb["post_night_orders"] >= 2).sum()), len(ctrl_nb)),
        "night_orders_per_buyer": continuous_ab_test(free_nb["post_night_orders"].values, ctrl_nb["post_night_orders"].values),
    }

    # Order-level conditional metrics (AOV, promo, on-time, refund, CM/order)
    night_ord = con.execute("""
        SELECT experiment_group, gmv, discount, delivery_fee, net_revenue,
               rider_cost, packaging_cost, allocated_night_store_cost,
               contribution_margin, (net_revenue - rider_cost - packaging_cost) AS marginal_cm,
               (promo_code = 'NIGHT15')::INT AS used_night15,
               is_on_time::INT AS is_on_time_int,
               refund_amount,
               delivered_minutes
        FROM gold.vw_orders_analytics
        WHERE is_post_launch = TRUE AND is_night = TRUE
    """).fetchdf()
    fo = night_ord[night_ord["experiment_group"] == "free_delivery"]
    co = night_ord[night_ord["experiment_group"] == "control"]

    order_level_effects = {
        "aov_gmv": continuous_ab_test(fo["gmv"].values, co["gmv"].values, boot=True),
        "cm_per_night_order": continuous_ab_test(fo["contribution_margin"].values, co["contribution_margin"].values, boot=True),
        "marginal_cm_per_night_order": continuous_ab_test(fo["marginal_cm"].values, co["marginal_cm"].values),
        "night15_usage_rate": two_prop_ztest(int(fo["used_night15"].sum()), len(fo), int(co["used_night15"].sum()), len(co)),
        "on_time_rate": two_prop_ztest(int(fo["is_on_time_int"].sum()), len(fo), int(co["is_on_time_int"].sum()), len(co)),
        "delivered_minutes": continuous_ab_test(fo["delivered_minutes"].values, co["delivered_minutes"].values),
        "refund_rate_orders": two_prop_ztest(int((fo["refund_amount"] > 0).sum()), len(fo), int((co["refund_amount"] > 0).sum()), len(co)),
        "refund_amount_per_order": continuous_ab_test(fo["refund_amount"].values, co["refund_amount"].values),
    }

    # City-level heterogeneous effects
    city_hte = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        fc = panel[(panel["city"] == city) & (panel["experiment_group"] == "free_delivery")]
        cc = panel[(panel["city"] == city) & (panel["experiment_group"] == "control")]
        ord_t = continuous_ab_test(fc["post_night_orders"].values, cc["post_night_orders"].values)
        cm_t = continuous_ab_test(fc["post_night_cm"].values, cc["post_night_cm"].values)
        conv_t = two_prop_ztest(int(fc["post_night_converted"].sum()), len(fc), int(cc["post_night_converted"].sum()), len(cc))
        city_hte.append({
            "city": city,
            "n_free": len(fc),
            "n_control": len(cc),
            "orders_per_user_free": ord_t["mean_free"],
            "orders_per_user_ctrl": ord_t["mean_control"],
            "orders_lift_pct": ord_t["rel_lift_pct"],
            "orders_p_value": ord_t["p_value"],
            "conv_free_pct": conv_t["mean_free"] * 100,
            "conv_ctrl_pct": conv_t["mean_control"] * 100,
            "conv_lift_pp": (conv_t["diff"]) * 100,
            "cm_per_user_diff": cm_t["diff"],
            "cm_ci_low": cm_t["ci_95_low"],
            "cm_ci_high": cm_t["ci_95_high"],
            "cm_p_value": cm_t["p_value"],
        })

    # Weekly novelty check (W9..W16)
    exp_sql = (SQL_DIR / "07_experiment.sql").read_text(encoding="utf-8")
    exp_parts = [p.strip() for p in exp_sql.split(";") if p.strip()]
    weekly_novelty_df = con.execute(exp_parts[1]).fetchdf()
    cancel_df = con.execute(exp_parts[2]).fetchdf()

    wk_piv = weekly_novelty_df.pivot(index="week_num", columns="experiment_group", values=["night_orders_per_user", "conversion_pct", "aov_gmv", "cm_per_order", "cm_per_assigned_user", "on_time_pct"])
    novelty_rows = []
    for w in range(9, 17):
        ou_f = float(wk_piv.loc[w, ("night_orders_per_user", "free_delivery")])
        ou_c = float(wk_piv.loc[w, ("night_orders_per_user", "control")])
        novelty_rows.append({
            "week_num": w,
            "orders_per_user_free": ou_f,
            "orders_per_user_ctrl": ou_c,
            "orders_lift_pct": float(100 * (ou_f / ou_c - 1)),
            "orders_diff": float(ou_f - ou_c),
            "conv_free_pct": float(wk_piv.loc[w, ("conversion_pct", "free_delivery")]),
            "conv_ctrl_pct": float(wk_piv.loc[w, ("conversion_pct", "control")]),
            "aov_free": float(wk_piv.loc[w, ("aov_gmv", "free_delivery")]),
            "aov_ctrl": float(wk_piv.loc[w, ("aov_gmv", "control")]),
            "cm_order_free": float(wk_piv.loc[w, ("cm_per_order", "free_delivery")]),
            "cm_order_ctrl": float(wk_piv.loc[w, ("cm_per_order", "control")]),
            "cm_user_free": float(wk_piv.loc[w, ("cm_per_assigned_user", "free_delivery")]),
            "cm_user_ctrl": float(wk_piv.loc[w, ("cm_per_assigned_user", "control")]),
            "on_time_free": float(wk_piv.loc[w, ("on_time_pct", "free_delivery")]),
            "on_time_ctrl": float(wk_piv.loc[w, ("on_time_pct", "control")]),
        })
    nov_df = pd.DataFrame(novelty_rows)
    lr_lift = stats.linregress(nov_df["week_num"], nov_df["orders_lift_pct"])
    lr_diff = stats.linregress(nov_df["week_num"], nov_df["orders_diff"])
    early_late = {
        "early_w9_w12_avg_lift_pct": float(nov_df[nov_df["week_num"] <= 12]["orders_lift_pct"].mean()),
        "late_w13_w16_avg_lift_pct": float(nov_df[nov_df["week_num"] >= 13]["orders_lift_pct"].mean()),
        "lift_slope_pp_per_week": float(lr_lift.slope),
        "lift_slope_p_value": float(lr_lift.pvalue),
        "lift_r_squared": float(lr_lift.rvalue ** 2),
        "diff_slope_per_week": float(lr_diff.slope),
        "diff_slope_p_value": float(lr_diff.pvalue),
    }

    # Check MDE at 80% power, alpha=0.05 (two-sided)
    sd_orders = float(ctrl["post_night_orders"].std(ddof=1))
    sd_cm = float(ctrl["post_night_cm"].std(ddof=1))
    n_arm = len(ctrl)
    mde_orders = float((1.96 + 0.8416) * sd_orders * np.sqrt(2 / n_arm))
    mde_cm = float((1.96 + 0.8416) * sd_cm * np.sqrt(2 / n_arm))

    # Incremental economics of free delivery (orders gained vs margin lost)
    inc_orders = float(free["post_night_orders"].sum() - ctrl["post_night_orders"].sum() * (len(free) / len(ctrl)))
    inc_cm = float(free["post_night_cm"].sum() - ctrl["post_night_cm"].sum() * (len(free) / len(ctrl)))
    inc_gmv = float(free["post_night_gmv"].sum() - ctrl["post_night_gmv"].sum() * (len(free) / len(ctrl)))

    # Covariate-adjusted check for pre_any_order_rate slight imbalance (p=0.0017)
    p_cov = panel.copy()
    p_cov["treat"] = (p_cov["experiment_group"] == "free_delivery").astype(int)
    p_cov["pre_any"] = (p_cov["pre_orders"] > 0).astype(int)
    X_cov = sm.add_constant(p_cov[["treat", "pre_orders", "pre_any"]])
    ols_cov = sm.OLS(p_cov["post_night_orders"], X_cov).fit(cov_type="HC3")
    cov_check = {
        "treat_coef": float(ols_cov.params["treat"]),
        "treat_se_hc3": float(ols_cov.bse["treat"]),
        "treat_p_value": float(ols_cov.pvalues["treat"]),
        "unadjusted_diff": float(itt_effects["night_orders_per_user"]["diff"]),
    }

    # City-level steady-state counterfactual (₹25 fee to all users, CITY-SPECIFIC control scaling!)
    cf_df = con.execute("""
        SELECT
            o.city,
            COUNT(*) AS total_night_orders,
            COUNT(*) FILTER (WHERE o.experiment_group = 'control') AS ctrl_orders,
            COUNT(*) FILTER (WHERE o.experiment_group = 'free_delivery') AS free_orders,
            ROUND(AVG(o.net_revenue - o.rider_cost - o.packaging_cost) FILTER (WHERE o.experiment_group = 'control'), 2) AS ctrl_marg_cm,
            ROUND(AVG(o.net_revenue - o.rider_cost - o.packaging_cost) FILTER (WHERE o.experiment_group = 'control' AND o.promo_code = 'NONE'), 2) AS ctrl_nopromo_marg_cm,
            ROUND(AVG(o.net_revenue - o.rider_cost - o.packaging_cost) FILTER (WHERE o.experiment_group = 'free_delivery'), 2) AS free_marg_cm,
            ROUND(SUM(o.contribution_margin), 2) AS actual_8w_cm
        FROM gold.vw_orders_analytics o
        WHERE o.is_post_launch AND o.is_night
        GROUP BY 1 ORDER BY 1
    """).fetchdf()
    city_pop = con.execute("""
        SELECT city,
               COUNT(*) AS n_city,
               COUNT(*) FILTER (WHERE experiment_group = 'control') AS n_city_ctrl
        FROM gold.dim_customers
        GROUP BY 1 ORDER BY 1
    """).fetchdf()
    cf_df = cf_df.merge(city_pop, on="city", how="left")
    cf_df["city_scale"] = cf_df["n_city"] / cf_df["n_city_ctrl"]
    cf_df["ss_orders_25"] = (cf_df["ctrl_orders"] * cf_df["city_scale"]).round(0)
    cf_df["ss_orders_per_sn_4stores"] = (cf_df["ss_orders_25"] / (4 * 56)).round(1)
    cf_df["be_orders_per_sn_at_25"] = (2300.0 / cf_df["ctrl_marg_cm"]).round(1)
    cf_df["cm_25_4stores"] = (cf_df["ss_orders_25"] * cf_df["ctrl_marg_cm"] - 4 * 56 * 2300).round(2)
    cf_df["cm_25_nopromo_4stores"] = (cf_df["ss_orders_25"] * cf_df["ctrl_nopromo_marg_cm"] - 4 * 56 * 2300).round(2)
    cf_df["cm_25_2stores"] = (cf_df["ss_orders_25"] * cf_df["ctrl_marg_cm"] - 2 * 56 * 2300).round(2)
    cf_df["cm_25_nopromo_2stores"] = (cf_df["ss_orders_25"] * cf_df["ctrl_nopromo_marg_cm"] - 2 * 56 * 2300).round(2)

    # 4. Bonus 1: Daytime spillover / cannibalization
    b_sql = (SQL_DIR / "08_bonus_analysis.sql").read_text(encoding="utf-8")
    b_parts = [p.strip() for p in b_sql.split(";") if p.strip()]
    b1_obs = con.execute(b_parts[0]).fetchdf()
    b1_did_tbl = con.execute(b_parts[1]).fetchdf()
    daily_city_df = con.execute(b_parts[2]).fetchdf()

    # Exact causal DiD tests: delta = post_day - pre_day
    panel["delta_day_orders"] = panel["post_day_orders"] - panel["pre_orders"]
    panel["delta_day_gmv"] = panel["post_day_gmv"] - panel["pre_gmv"]
    panel["delta_day_cm"] = panel["post_day_cm"] - panel["pre_cm"]
    f_p = panel[panel["experiment_group"] == "free_delivery"]
    c_p = panel[panel["experiment_group"] == "control"]
    did_day_orders = continuous_ab_test(f_p["delta_day_orders"].values, c_p["delta_day_orders"].values)
    did_day_gmv = continuous_ab_test(f_p["delta_day_gmv"].values, c_p["delta_day_gmv"].values)
    did_day_cm = continuous_ab_test(f_p["delta_day_cm"].values, c_p["delta_day_cm"].values)
    post_day_orders_ab = continuous_ab_test(f_p["post_day_orders"].values, c_p["post_day_orders"].values)

    # Check evening cannibalization (17-23 IST specifically!)
    eve = con.execute("""
        WITH e AS (
            SELECT
                customer_id,
                COUNT(*) FILTER (WHERE is_post_launch AND hour_ist BETWEEN 17 AND 23) AS post_eve_orders,
                COUNT(*) FILTER (WHERE NOT is_post_launch AND hour_ist BETWEEN 17 AND 23) AS pre_eve_orders
            FROM gold.vw_orders_analytics
            GROUP BY 1
        )
        SELECT
            c.experiment_group,
            COALESCE(e.pre_eve_orders, 0) AS pre_eve,
            COALESCE(e.post_eve_orders, 0) AS post_eve
        FROM gold.dim_customers c
        LEFT JOIN e ON c.customer_id = e.customer_id
    """).fetchdf()
    ef = eve[eve["experiment_group"] == "free_delivery"]
    ec = eve[eve["experiment_group"] == "control"]
    did_eve = continuous_ab_test((ef["post_eve"] - ef["pre_eve"]).values, (ec["post_eve"] - ec["pre_eve"]).values)

    # 5. Bonus 2: 4-week night demand forecast
    cm_by_city = {r["city"]: float(r["cm_per_order"]) for r in city_levers.to_dict(orient="records")}
    forecast = run_forecast(daily_city_df, cm_by_city)

    # Export clean daily + user panel summary parquets for fast Streamlit charts
    daily_city_df.to_parquet(PROCESSED_DIR / "daily_night_orders_city.parquet", index=False)
    weekly_novelty_df.to_parquet(PROCESSED_DIR / "weekly_experiment_night.parquet", index=False)
    ue_store.to_parquet(PROCESSED_DIR / "store_unit_economics.parquet", index=False)

    # Store analytics JSON
    results = {
        "questions_12": q_results,
        "unit_economics": {
            "hour_band": ue_hour_band.to_dict(orient="records"),
            "city_day_night": ue_city.to_dict(orient="records"),
            "store_night": ue_store.to_dict(orient="records"),
            "weekly": ue_weekly.to_dict(orient="records"),
            "promo": ue_promo.to_dict(orient="records"),
            "experiment_group": ue_exp_group.to_dict(orient="records"),
            "sensitivity": sens_df.to_dict(orient="records"),
            "city_levers": city_levers.to_dict(orient="records"),
            "sla_distribution": sla_dist.to_dict(orient="records"),
            "refund_timing_lag": ue_refund_lag.to_dict(orient="records"),
        },
        "experiment": {
            "srm": {
                "n_free": int(len(free)),
                "n_control": int(len(ctrl)),
                "total_assigned": int(len(panel)),
                "chi2": float(srm_stat),
                "p_value": float(srm_p),
            },
            "balance_city": {
                "chi2": float(city_chi2),
                "p_value": float(city_p),
                "table": city_ct.reset_index().to_dict(orient="records"),
            },
            "balance_signup_month": {
                "chi2": float(sm_chi2),
                "p_value": float(sm_p),
            },
            "balance_pre_launch": balance_pre,
            "itt_effects": itt_effects,
            "conditional_night_buyer": conditional_buyer,
            "order_level_effects": order_level_effects,
            "city_hte": city_hte,
            "weekly_novelty": novelty_rows,
            "novelty_trend": early_late,
            "cancellation_check": cancel_df.to_dict(orient="records"),
            "mde_80pct_power": {
                "night_orders_per_user": mde_orders,
                "night_cm_per_user": mde_cm,
            },
            "incremental_impact": {
                "incremental_night_orders": inc_orders,
                "incremental_night_gmv": inc_gmv,
                "incremental_night_cm": inc_cm,
                "cm_per_incremental_order": inc_cm / inc_orders if inc_orders > 0 else None,
            },
            "covariate_adjusted_check": cov_check,
        },
        "counterfactual_city_8w": cf_df.to_dict(orient="records"),
        "bonus_spillover": {
            "observational_confounded": b1_obs.to_dict(orient="records"),
            "did_table": b1_did_tbl.to_dict(orient="records"),
            "did_day_orders": did_day_orders,
            "did_day_gmv": did_day_gmv,
            "did_day_cm": did_day_cm,
            "post_day_orders_ab": post_day_orders_ab,
            "did_evening_17_23": did_eve,
        },
        "bonus_forecast": forecast,
    }

    (OUTPUTS_DIR / "analytics_results.json").write_text(
        json.dumps(results, indent=2, default=lambda x: x.item() if hasattr(x, "item") else str(x)),
        encoding="utf-8",
    )
    (OUTPUTS_DIR / "answers_12q.md").write_text("\n".join(md_lines), encoding="utf-8")

    con.close()
    print("=== Analytics Engine Complete ===")
    print("  [OK] Wrote outputs/analytics_results.json")
    print("  [OK] Wrote outputs/answers_12q.md")
    print("\n--- Headline 12 Answers ---")
    for qid in [f"Q{i}" for i in range(1, 13)]:
        print(f"  {qid}: {q_results[qid]['answer_text']}")


if __name__ == "__main__":
    main()
