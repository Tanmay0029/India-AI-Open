"""
make_charts.py — Publication-Grade Static Visuals for PDF Report & Walkthrough

Design system:
- Clean corporate palette (colorblind-safe Okabe-Ito-inspired):
    Navy   #1B2A4A  (titles, control/baseline, structure)
    Teal   #0F9D8A  (positive, profit, after-fix, daytime)
    Coral  #D94F4F  (loss, negative margin, naive bug, risk)
    Amber  #E69F00  (free delivery highlight, warning, threshold)
    Slate  #64748B  (secondary text, gridlines)
- Subtle light grid, desaturated spines removed, direct data labels, crisp 180 DPI.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs" / "charts"

NAVY = "#1B2A4A"
TEAL = "#0F9D8A"
CORAL = "#D94F4F"
AMBER = "#E69F00"
BLUE = "#2E6FBB"
SLATE = "#64748B"
LIGHT = "#F1F5F9"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9.5,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.titlecolor": NAVY,
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": "#E2E8F0",
    "grid.linewidth": 0.6,
    "grid.alpha": 0.8,
    "axes.axisbelow": True,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def save(fig: plt.Figure, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  [OK] {path.name}")


def chart_01_dq_funnel(dq: dict) -> None:
    steps = dq["dq_steps"]
    labels = [
        "Raw Ingested\n(bronze.orders_raw)",
        "City Fixed\n(13 → 4 spellings)",
        "UTC → IST\n(legacy_pos +5h30)",
        "Dedupe order_id\n(-3,702 rows)",
        "Drop QA Tests\n(-900 unique)",
        "Split Cancelled\n(-8,661 rows)",
        "Link -R Refunds\n(-10,005 → fact)",
    ]
    vals = [s["rows_after"] for s in steps]
    colors = [NAVY, BLUE, BLUE, AMBER, CORAL, SLATE, TEAL]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.3), gridspec_kw={"width_ratios": [1.55, 1.0]})

    y = np.arange(len(labels))[::-1]
    bars = ax1.barh(y, vals, color=colors, height=0.62, edgecolor="white", linewidth=0.8)
    ax1.set_yticks(y)
    ax1.set_yticklabels(labels, fontsize=8.5)
    ax1.set_xlim(0, 415000)
    ax1.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    ax1.set_title("M1: Before → After ETL Row Reconciliation", loc="left", pad=10)
    for b, v in zip(bars, vals):
        ax1.text(v + 4000, b.get_y() + b.get_height() / 2, f"{v:,.0f}", va="center", fontsize=8.2, fontweight="bold", color=NAVY)

    # Right panel: naive vs proper duplicate detection
    db = dq["dup_breakdown"]
    cats = ["Naive\nSELECT DISTINCT *", "Clean order_id\n(Non-Test Only)", "Clean order_id\n(All Raw Rows)"]
    dvals = [db["exact_full_row_dups"], db["non_test_dup_order_id_rows"], db["total_dup_order_id_rows"]]
    dcols = [CORAL, BLUE, TEAL]
    xb = ax2.bar(cats, dvals, color=dcols, width=0.58, edgecolor="white")
    ax2.set_ylim(0, 4550)
    ax2.set_title("Why Normalizing First Catches 3.3× More Dupes", loc="left", pad=10)
    ax2.set_ylabel("Duplicate rows removed")
    for b, v in zip(xb, dvals):
        ax2.text(b.get_x() + b.get_width() / 2, v + 90, f"{v:,.0f}", ha="center", fontsize=9, fontweight="bold", color=NAVY)
    ax2.annotate("+2,569 missed\nby DISTINCT *", xy=(0, 1300), xytext=(0.0, 2450),
                 fontsize=7.6, color=CORAL, fontweight="bold", ha="center",
                 bbox=dict(facecolor="white", edgecolor="#FECACA", boxstyle="round,pad=0.25", lw=0.7),
                 arrowprops=dict(arrowstyle="->", color=CORAL, lw=1.0))
    ax2.tick_params(axis="x", labelsize=8)

    fig.suptitle("Data Quality Cleaning Pipeline — Zero Lost Rows (340,249 → 316,981 Delivered)", x=0.01, ha="left", fontsize=12.5, fontweight="bold", color=NAVY, y=1.02)
    fig.tight_layout()
    save(fig, "01_m1_dq_funnel.png")


def chart_02_tz_and_refund_lag(dq: dict) -> None:
    ht = pd.DataFrame(dq["hourly_tz_check"])
    ht["app_pct"] = 100 * ht["app_cnt"] / ht["app_cnt"].sum()
    ht["pos_raw_pct"] = 100 * ht["pos_raw_cnt"] / ht["pos_raw_cnt"].sum()
    ht["pos_ist_pct"] = 100 * ht["pos_ist_cnt"] / ht["pos_ist_cnt"].sum()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.2))

    # Left: UTC vs IST proof
    ax1.axvspan(-0.4, 3.4, color=AMBER, alpha=0.12, label="Night window (00–04 IST)")
    ax1.plot(ht["hour"], ht["pos_raw_pct"], color=CORAL, linestyle="--", linewidth=2.0, label="legacy_pos RAW (UTC — WRONG)")
    ax1.plot(ht["hour"], ht["app_pct"], color=NAVY, linewidth=2.3, label="app (IST baseline)")
    ax1.plot(ht["hour"], ht["pos_ist_pct"], color=TEAL, linewidth=1.8, marker="o", markersize=3.5, label="legacy_pos CONVERTED (+05:30 IST)")
    ax1.set_xticks(range(0, 24, 2))
    ax1.set_xlabel("Hour of day")
    ax1.set_ylabel("Share of source's orders (%)")
    ax1.set_title("Trap 1: UTC→IST Aligns legacy_pos Exactly to app", loc="left", pad=8)
    ax1.legend(fontsize=7.3, frameon=True, facecolor="white", edgecolor="#E2E8F0", loc="upper left")

    # Right: +6h refund lag flip
    rt = pd.DataFrame(dq["refund_timing_comparison"])
    bucket_labels = ["Pre-Launch\nDay", "Pre-Launch\nNight (FAKE!)", "Post-Launch\nDay", "Post-Launch\nNight"]
    x = np.arange(4)
    w = 0.36
    naive_k = rt["naive_gmv"] / 1000.0
    corr_k = rt["correct_gmv"] / 1000.0
    b1 = ax2.bar(x - w / 2, naive_k, width=w, color=CORAL, label="Naive (refund ts, +6h lag)")
    b2 = ax2.bar(x + w / 2, corr_k, width=w, color=TEAL, label="Fixed (parent order ts)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(bucket_labels, fontsize=8.2)
    ax2.set_ylabel("Refunded GMV (₹ Thousands)")
    ax2.set_ylim(0, 1850)
    ax2.set_title("Trap 2: +6h Refund Lag Flips 4,303 Refunds", loc="left", pad=8)
    for b in list(b1) + list(b2):
        h = b.get_height()
        ax2.text(b.get_x() + b.get_width() / 2, h + 28, f"₹{h:,.0f}K", ha="center", fontsize=6.9, color=NAVY, fontweight="bold")
    ax2.legend(fontsize=7.6, frameon=True, facecolor="white", edgecolor="#E2E8F0", loc="upper right")

    fig.tight_layout()
    save(fig, "02_m1_tz_and_refund_lag.png")


def chart_03_margin_waterfall(ar: dict) -> None:
    sens = pd.DataFrame(ar["unit_economics"]["sensitivity"]).set_index("day_night")

    def plot_wf(ax, row, title):
        gm_goods = 0.22 * (row["aov_gmv"] - row["avg_discount"])
        steps = [
            ("22% Goods\nMargin", gm_goods, "add"),
            ("+ Delivery\nFee", row["avg_delivery_fee"], "add"),
            ("Net\nRevenue", row["net_rev_per_order"], "total"),
            ("− Rider\nCost", -row["rider_cost_per_order"], "sub"),
            ("− Pack-\naging", -row["packaging_per_order"], "sub"),
            ("− Night\nStore", -row["store_cost_per_order"], "sub"),
            ("Contrib.\nMargin", row["cm_spec_per_order"], "end"),
        ]
        bottoms, heights, cols = [], [], []
        running = 0.0
        for name, val, kind in steps:
            if kind == "add":
                bottoms.append(running)
                heights.append(val)
                cols.append(TEAL)
                running += val
            elif kind == "sub":
                running += val
                bottoms.append(running)
                heights.append(-val)
                cols.append(CORAL if val != 0 else SLATE)
            elif kind == "total":
                bottoms.append(0)
                heights.append(val)
                cols.append(BLUE)
            else:
                bottoms.append(min(0, val))
                heights.append(abs(val))
                cols.append(TEAL if val >= 0 else CORAL)
        x = np.arange(len(steps))
        ax.bar(x, heights, bottom=bottoms, color=cols, width=0.62, edgecolor="white")
        ax.axhline(0, color=NAVY, linewidth=0.9)
        ax.set_xticks(x)
        ax.set_xticklabels([s[0] for s in steps], fontsize=7.6)
        ax.set_ylabel("₹ per delivered order")
        ax.set_title(title, loc="left", pad=8)
        for i, (_, val, kind) in enumerate(steps):
            top = bottoms[i] + heights[i]
            if kind == "end" and val < 0:
                ax.text(i, bottoms[i] - 5, f"−₹{abs(val):.2f}", ha="center", va="top", fontsize=7.8, fontweight="bold", color=CORAL)
            else:
                if val == 0:
                    lbl = "₹0"
                elif kind == "add" and i == 1:
                    lbl = f"+₹{val:.1f}"
                elif kind == "sub":
                    lbl = f"−₹{abs(val):.1f}"
                else:
                    lbl = f"₹{val:.2f}"
                ax.text(i, top + 3.5, lbl, ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=NAVY)
        ax.set_ylim(-48, 172)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.4), sharey=True)
    plot_wf(ax1, sens.loc["Night"], "Night (00–04 IST)  |  AOV ₹475.08  |  29,343 orders")
    plot_wf(ax2, sens.loc["Day"], "Day (Other Hours)  |  AOV ₹575.30  |  144,383 orders")
    fig.suptitle("M2: Unit Economics Bridge — Night Burns ₹21.52/Order vs Day Earns ₹97.17/Order", x=0.01, ha="left", fontsize=12, fontweight="bold", color=NAVY, y=1.02)
    fig.tight_layout()
    save(fig, "03_m2_margin_waterfall.png")


def chart_04_city_economics(ar: dict) -> None:
    cl = pd.DataFrame(ar["unit_economics"]["city_levers"]).sort_values("cm_per_order")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.2))

    # Left: Night CM per order by city
    y = np.arange(len(cl))
    cols = [CORAL if v < -20 else AMBER for v in cl["cm_per_order"]]
    bars = ax1.barh(y, cl["cm_per_order"], color=cols, height=0.58)
    ax1.axvline(0, color=NAVY, linewidth=1.0)
    ax1.set_yticks(y)
    ax1.set_yticklabels(cl["city"], fontsize=9.5, fontweight="bold")
    ax1.set_xlim(-68, 12)
    ax1.set_xlabel("Contribution Margin per Night Order (₹)")
    ax1.set_title("Q7: Hyderabad Has Worst Night Unit Margin", loc="left", pad=8)
    for b, r in zip(bars, cl.itertuples()):
        lbl_cm = f"−₹{abs(r.cm_per_order):.2f}" if r.cm_per_order < 0 else f"₹{r.cm_per_order:.2f}"
        lbl_tot = f"−₹{abs(r.total_cm)/1000:.0f}K" if r.total_cm < 0 else f"₹{r.total_cm/1000:.0f}K"
        ax1.text(r.cm_per_order - 1.5, b.get_y() + b.get_height() / 2,
                 f"{lbl_cm}\n({lbl_tot})",
                 va="center", ha="right", fontsize=7.6, fontweight="bold", color=NAVY)

    # Right: Store-night scale vs breakeven thresholds
    cf = pd.DataFrame(ar["counterfactual_city_8w"]).set_index("city").loc[cl["city"]]
    x = np.arange(len(cl))
    cols2 = [TEAL if v >= 40 else CORAL for v in cl["avg_orders_per_store_night"]]
    bars2 = ax2.bar(x, cl["avg_orders_per_store_night"], color=cols2, width=0.56)
    ax2.axhline(47.0, color=NAVY, linestyle="--", linewidth=1.6, label="Blended breakeven (~47/night)")
    ax2.axhline(37.1, color=AMBER, linestyle="-.", linewidth=1.6, label="₹25-fee breakeven (~37/night)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(cl["city"], fontsize=9)
    ax2.set_ylim(0, 58)
    ax2.set_ylabel("Avg Delivered Orders / Store-Night")
    ax2.set_title("Scale Gap Drives the City Loss Split", loc="left", pad=8)
    for b, v in zip(bars2, cl["avg_orders_per_store_night"]):
        ax2.text(b.get_x() + b.get_width() / 2, v + 0.9 if v < 43 else v - 3.6,
                 f"{v:.1f}", ha="center", fontsize=9, fontweight="bold",
                 color="white" if v >= 43 else NAVY)
    ax2.legend(fontsize=7.6, frameon=True, facecolor="white", edgecolor="#E2E8F0", loc="upper left")

    fig.tight_layout()
    save(fig, "04_m2_city_economics_and_breakeven.png")


def chart_05_hour_band_sla(ar: dict) -> None:
    hb = pd.DataFrame(ar["unit_economics"]["hour_band"])
    hb = hb[hb["period"].str.startswith("Post")].sort_values("hour_band")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.1))
    cols = [CORAL if v < 0 else (AMBER if v < 95 else TEAL) for v in hb["cm_per_order"]]
    b1 = ax1.bar(hb["hour_band"], hb["cm_per_order"], color=cols, width=0.58)
    ax1.axhline(0, color=NAVY, linewidth=0.9)
    ax1.set_ylim(-38, 118)
    ax1.set_ylabel("Contribution Margin / Order (₹)")
    ax1.set_title("CM / Order by Hour Band (Post-Launch)", loc="left", pad=8)
    ax1.tick_params(axis="x", labelsize=7.7, rotation=12)
    for b, v in zip(b1, hb["cm_per_order"]):
        y_pos = v + 2.5 if v >= 0 else v - 3.0
        va = "bottom" if v >= 0 else "top"
        v_lbl = f"−₹{abs(v):.1f}" if v < 0 else f"₹{v:.1f}"
        ax1.text(b.get_x() + b.get_width() / 2, y_pos, v_lbl, ha="center", va=va, fontsize=8, fontweight="bold", color=NAVY)

    # Right: On-time % paradox (SLA relaxed from 10 to 15 min!)
    sla = pd.DataFrame(ar["unit_economics"]["sla_distribution"]).set_index("day_night").loc[["Night", "Day"]]
    x = np.arange(2)
    w = 0.34
    ax2.bar(x - w / 2, sla["avg_promised"], width=w, color=SLATE, label="Promised SLA (min)")
    ax2.bar(x + w / 2, sla["avg_delivered"], width=w, color=BLUE, label="Avg Delivered (min)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(["Night (00–04 IST)\nOn-time: 80.3%", "Day (Other Hours)\nOn-time: 66.6%"], fontsize=9, fontweight="bold")
    ax2.set_ylim(0, 19.5)
    ax2.set_ylabel("Minutes")
    ax2.set_title("SLA Paradox: Night Is Slower Yet Higher On-Time %", loc="left", pad=8)
    for i, r in enumerate(sla.itertuples()):
        ax2.text(i - w / 2, r.avg_promised + 0.4, f"{r.avg_promised:.0f}m", ha="center", fontsize=8.5, fontweight="bold", color=NAVY)
        ax2.text(i + w / 2, r.avg_delivered + 0.4, f"{r.avg_delivered:.1f}m", ha="center", fontsize=8.5, fontweight="bold", color=BLUE)
    ax2.legend(fontsize=8, frameon=True, facecolor="white", edgecolor="#E2E8F0")

    fig.tight_layout()
    save(fig, "05_m2_hour_band_and_sla.png")


def chart_06_experiment_effects(ar: dict) -> None:
    exp = ar["experiment"]
    itt = exp["itt_effects"]
    ord_e = exp["order_level_effects"]

    metrics = [
        ("Night Conversion %", itt["night_conversion_rate"]["rel_lift_pct"],
         100 * itt["night_conversion_rate"]["ci_95_low"] / itt["night_conversion_rate"]["mean_control"],
         100 * itt["night_conversion_rate"]["ci_95_high"] / itt["night_conversion_rate"]["mean_control"],
         itt["night_conversion_rate"]["p_value"]),
        ("Night Repeat (All Users)", itt["night_repeat_rate_all_users"]["rel_lift_pct"],
         100 * itt["night_repeat_rate_all_users"]["ci_95_low"] / itt["night_repeat_rate_all_users"]["mean_control"],
         100 * itt["night_repeat_rate_all_users"]["ci_95_high"] / itt["night_repeat_rate_all_users"]["mean_control"],
         itt["night_repeat_rate_all_users"]["p_value"]),
        ("Night Orders / User (Q12)", itt["night_orders_per_user"]["rel_lift_pct"],
         100 * itt["night_orders_per_user"]["boot_ci_95_low"] / itt["night_orders_per_user"]["mean_control"],
         100 * itt["night_orders_per_user"]["boot_ci_95_high"] / itt["night_orders_per_user"]["mean_control"],
         itt["night_orders_per_user"]["p_value"]),
        ("Night GMV / User", itt["night_gmv_per_user"]["rel_lift_pct"],
         100 * itt["night_gmv_per_user"]["boot_ci_95_low"] / itt["night_gmv_per_user"]["mean_control"],
         100 * itt["night_gmv_per_user"]["boot_ci_95_high"] / itt["night_gmv_per_user"]["mean_control"],
         itt["night_gmv_per_user"]["p_value"]),
        ("Night AOV (Conditional)", ord_e["aov_gmv"]["rel_lift_pct"],
         100 * ord_e["aov_gmv"]["ci_95_low"] / ord_e["aov_gmv"]["mean_control"],
         100 * ord_e["aov_gmv"]["ci_95_high"] / ord_e["aov_gmv"]["mean_control"],
         ord_e["aov_gmv"]["p_value"]),
        ("Total CM / User (All Hrs)", itt["total_cm_per_user"]["rel_lift_pct"],
         100 * itt["total_cm_per_user"]["boot_ci_95_low"] / itt["total_cm_per_user"]["mean_control"],
         100 * itt["total_cm_per_user"]["boot_ci_95_high"] / itt["total_cm_per_user"]["mean_control"],
         itt["total_cm_per_user"]["p_value"]),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.3), gridspec_kw={"width_ratios": [1.35, 1.0]})

    y = np.arange(len(metrics))[::-1]
    for yi, (lbl, est, lo, hi, p) in zip(y, metrics):
        col = SLATE if p >= 0.05 else (CORAL if est < 0 else TEAL)
        ax1.errorbar(est, yi, xerr=[[est - lo], [hi - est]], fmt="o", color=col, ecolor=col, elinewidth=2.2, capsize=4.5, markersize=7)
        sig = "n.s." if p >= 0.05 else ("p<0.001" if p < 0.001 else f"p={p:.3f}")
        ax1.text(hi + 0.9, yi, f"{est:+.1f}% ({sig})", va="center", fontsize=7.8, fontweight="bold", color=NAVY)
    ax1.axvline(0, color=NAVY, linestyle="--", linewidth=1.0)
    ax1.set_yticks(y)
    ax1.set_yticklabels([m[0] for m in metrics], fontsize=8.6)
    ax1.set_xlim(-12, 30)
    ax1.set_xlabel("Relative Lift: Free Delivery vs Control (%) — 95% CI")
    ax1.set_title("M4: Pooled ITT Treatment Effects (W9–W16)", loc="left", pad=8)

    # Right: City HTE on CM / Assigned User (absolute ₹)
    hte = pd.DataFrame(exp["city_hte"]).sort_values("cm_per_user_diff")
    yc = np.arange(len(hte))
    for yi, r in zip(yc, hte.itertuples()):
        ax2.errorbar(r.cm_per_user_diff, yi,
                     xerr=[[r.cm_per_user_diff - r.cm_ci_low], [r.cm_ci_high - r.cm_per_user_diff]],
                     fmt="s", color=CORAL, ecolor=CORAL, elinewidth=2.2, capsize=4.5, markersize=7)
        c_lbl = f"−₹{abs(r.cm_per_user_diff):.2f}/user" if r.cm_per_user_diff < 0 else f"₹{r.cm_per_user_diff:.2f}/user"
        ax2.text(r.cm_per_user_diff, yi + 0.24, f"{c_lbl} (+{r.orders_lift_pct:.1f}% ord)",
                 ha="center", fontsize=7.4, fontweight="bold", color=NAVY)
    ax2.axvline(0, color=NAVY, linestyle="--", linewidth=1.0)
    ax2.set_yticks(yc)
    ax2.set_yticklabels(hte["city"], fontsize=9, fontweight="bold")
    ax2.set_xlim(-31, 2)
    ax2.set_ylim(-0.6, 3.7)
    ax2.set_xlabel("Night CM Δ per Assigned User (₹) — 95% CI")
    ax2.set_title("Every City Loses Margin on Free Delivery", loc="left", pad=8)

    fig.tight_layout()
    save(fig, "06_m4_experiment_effects.png")


def chart_07_novelty_curve(ar: dict) -> None:
    nov = pd.DataFrame(ar["experiment"]["weekly_novelty"])
    tr = ar["experiment"]["novelty_trend"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.2))

    # Left: Weekly orders per assigned user
    ax1.plot(nov["week_num"], nov["orders_per_user_free"], marker="o", linewidth=2.3, color=AMBER, label="Free Delivery (₹0)")
    ax1.plot(nov["week_num"], nov["orders_per_user_ctrl"], marker="s", linewidth=2.3, color=NAVY, label="Control (₹25)")
    ax1.fill_between(nov["week_num"], nov["orders_per_user_ctrl"], nov["orders_per_user_free"],
                     where=nov["orders_per_user_free"] >= nov["orders_per_user_ctrl"],
                     color=AMBER, alpha=0.14)
    ax1.set_xticks(nov["week_num"])
    ax1.set_xticklabels([f"W{w}" for w in nov["week_num"]])
    ax1.set_ylim(0.068, 0.118)
    ax1.set_ylabel("Night Orders / Assigned User / Week")
    ax1.set_title("Gap Closes Completely by Week 16", loc="left", pad=8)
    ax1.legend(fontsize=8.2, frameon=True, facecolor="white", edgecolor="#E2E8F0")

    # Right: Weekly % lift + OLS decay line
    cols = [CORAL if v < 0 else (AMBER if v < 15 else TEAL) for v in nov["orders_lift_pct"]]
    bars = ax2.bar(nov["week_num"], nov["orders_lift_pct"], color=cols, width=0.58)
    # Fit line
    x = nov["week_num"].values
    y_fit = np.polyval(np.polyfit(x, nov["orders_lift_pct"].values, 1), x)
    ax2.plot(x, y_fit, color=NAVY, linestyle="--", linewidth=1.8,
             label=f"Trend: {tr['lift_slope_pp_per_week']:.2f} pp/wk (R²={tr['lift_r_squared']:.2f}, p={tr['lift_slope_p_value']:.4f})")
    ax2.axhline(0, color=NAVY, linewidth=0.9)
    ax2.set_xticks(x)
    ax2.set_xticklabels([f"W{w}" for w in x])
    ax2.set_ylim(-6, 44)
    ax2.set_ylabel("Lift: Free Delivery vs Control (%)")
    w16_v = nov["orders_lift_pct"].iloc[-1]
    ax2.set_title(f"Novelty Decay: {nov['orders_lift_pct'].iloc[0]:+.1f}% (W9) → {w16_v:+.2f}% (W16)", loc="left", pad=8)
    for b, v in zip(bars, nov["orders_lift_pct"]):
        yp = v + 0.9 if v >= 0 else v - 1.2
        va = "bottom" if v >= 0 else "top"
        txt = f"{v:+.2f}%" if abs(v) < 0.2 else f"{v:+.1f}%"
        ax2.text(b.get_x() + b.get_width() / 2, yp, txt, ha="center", va=va, fontsize=7.5, fontweight="bold", color=NAVY,
                 bbox=dict(facecolor="white", edgecolor="none", alpha=0.88, pad=0.8))
    ax2.legend(fontsize=7.6, frameon=True, facecolor="white", edgecolor="#E2E8F0", loc="upper right")

    fig.suptitle("Smoking Gun: Headline +14.85% Free-Delivery Lift Was a Temporary Novelty Effect", x=0.01, ha="left", fontsize=12, fontweight="bold", color=NAVY, y=1.02)
    fig.tight_layout()
    save(fig, "07_m4_novelty_curve.png")


def chart_08_bonus_spillover_forecast(ar: dict) -> None:
    sp = ar["bonus_spillover"]
    fc = ar["bonus_forecast"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.3), gridspec_kw={"width_ratios": [1.0, 1.45]})

    # Left: Causal DiD vs Night loss (per assigned user, 95% CI)
    items = [
        ("Day Orders Δ\n(DiD, p=0.125)", sp["did_day_orders"]["diff"], sp["did_day_orders"]["ci_95_low"], sp["did_day_orders"]["ci_95_high"], SLATE),
        ("Evening 17–23 Δ\n(DiD, p=0.072)", sp["did_evening_17_23"]["diff"], sp["did_evening_17_23"]["ci_95_low"], sp["did_evening_17_23"]["ci_95_high"], BLUE),
    ]
    y = np.arange(len(items))[::-1]
    for yi, (lbl, est, lo, hi, col) in zip(y, items):
        ax1.errorbar(est, yi, xerr=[[est - lo], [hi - est]], fmt="o", color=col, ecolor=col, elinewidth=2.3, capsize=5, markersize=8)
        ax1.text(est, yi + 0.2, f"{est:+.3f} ord/user\n[{lo:+.3f}, {hi:+.3f}]", ha="center", fontsize=7.6, color=NAVY, fontweight="bold")
    ax1.axvline(0, color=NAVY, linestyle="--", linewidth=1.0)
    ax1.set_yticks(y)
    ax1.set_yticklabels([i[0] for i in items], fontsize=8.4)
    ax1.set_ylim(-0.55, 1.65)
    ax1.set_xlim(-0.03, 0.11)
    ax1.set_xlabel("DiD Effect: Free − Control (orders/user, 95% CI)")
    ax1.set_title("Bonus 1: Daytime DiD (No Sig. Spillover)", loc="left", pad=8, fontsize=10.4)

    # Right: Actual 56 nights + 28-night forecast
    act = pd.DataFrame(fc["actual_daily"])
    act["dt"] = pd.to_datetime(act["date_ist"])
    fdf = pd.DataFrame(fc["total_forecast_4w"])
    fdf["dt"] = pd.to_datetime(fdf["date_ist"])

    ax2.plot(act["dt"], act["night_orders"], color=NAVY, linewidth=1.7, label="Actual Night Orders (W9–W16)")
    ax2.plot(fdf["dt"], fdf["forecast"], color=TEAL, linewidth=2.0, linestyle="--", label="Forecast: Holt-Winters(7) (W17–W20)")
    ax2.fill_between(fdf["dt"], fdf["lo_95"], fdf["hi_95"], color=TEAL, alpha=0.14, label="95% PI")
    ax2.fill_between(fdf["dt"], fdf["lo_80"], fdf["hi_80"], color=TEAL, alpha=0.26, label="80% PI")
    ax2.axvline(act["dt"].iloc[-1], color=AMBER, linestyle=":", linewidth=1.6)
    ax2.text(act["dt"].iloc[-1], 665, " Forecast →", fontsize=7.5, color=AMBER, fontweight="bold", va="top")
    ax2.set_ylim(380, 680)
    ax2.set_ylabel("Daily Night Orders (4 Cities)")
    ax2.set_title(f"Bonus 2: 4-Wk Forecast = {fc['total_forecast_4w_sum']:,.0f} Orders (MAPE {fc['backtest_metrics']['holt_winters_add_7']['mape_pct']:.1f}%)", loc="left", pad=8, fontsize=10.4)
    ax2.legend(fontsize=7.2, frameon=True, facecolor="white", edgecolor="#E2E8F0", loc="lower left")
    ax2.tick_params(axis="x", rotation=20, labelsize=7.5)

    fig.tight_layout()
    save(fig, "08_bonus_spillover_forecast.png")


def chart_09_cfo_counterfactual(ar: dict) -> None:
    cf = pd.DataFrame(ar["counterfactual_city_8w"])
    # Compare 4 strategies across 8 weeks
    s0 = cf["actual_8w_cm"].sum() / 1000
    s1 = cf["cm_25_4stores"].sum() / 1000
    s2 = cf["cm_25_nopromo_4stores"].sum() / 1000
    # Tiered: Ben/Mum keep 4 stores at ₹25 + drop NIGHT15; Gur/Hyd consolidate 4->2 at ₹25 + drop NIGHT15
    tiered = (
        cf.loc[cf["city"].isin(["Bengaluru", "Mumbai"]), "cm_25_nopromo_4stores"].sum()
        + cf.loc[cf["city"].isin(["Gurugram", "Hyderabad"]), "cm_25_nopromo_2stores"].sum()
    ) / 1000

    labels = [
        "Status Quo\n(50% Free + NIGHT15\n16 stores)",
        "Step 1: End Free\nDelivery (₹25 all)\n16 stores",
        "Step 2: + Drop\nNIGHT15 Promo\n16 stores",
        "Step 3: + Hub pilot\n(Gur/Hyd 4→2 stores)*\n12 stores",
    ]
    vals = [s0, s1, s2, tiered]
    cols = [CORAL, AMBER, BLUE, TEAL]

    fig, ax = plt.subplots(figsize=(9.2, 3.8))
    bars = ax.bar(labels, vals, color=cols, width=0.56, edgecolor="white")
    ax.axhline(0, color=NAVY, linewidth=1.0)
    ax.set_ylim(-760, 310)
    ax.set_ylabel("8-Week Night Contribution Margin (₹ Thousands)")
    s0_lbl = f"+₹{abs(s0):,.0f}K" if s0 >= 0 else f"−₹{abs(s0):,.0f}K"
    t_lbl = f"+₹{abs(tiered):,.0f}K" if tiered >= 0 else f"−₹{abs(tiered):,.0f}K"
    ax.set_title(f"Path to Night Profitability: From {s0_lbl} to {t_lbl} Over 8 Wks (*at 100% Hub Retention)", loc="left", pad=10)
    for b, v in zip(bars, vals):
        yp = v + 18 if v >= 0 else v - 22
        va = "bottom" if v >= 0 else "top"
        v_lbl = f"+₹{abs(v):,.0f}K" if v >= 0 else f"−₹{abs(v):,.0f}K"
        ax.text(b.get_x() + b.get_width() / 2, yp, v_lbl, ha="center", va=va, fontsize=9.5, fontweight="bold", color=NAVY)
    fig.tight_layout()
    save(fig, "09_cfo_counterfactual.png")


def main() -> None:
    dq = json.loads((ROOT / "outputs" / "dq_audit.json").read_text(encoding="utf-8"))
    ar = json.loads((ROOT / "outputs" / "analytics_results.json").read_text(encoding="utf-8"))
    print("=== Generating Report Charts (180 DPI) ===")
    chart_01_dq_funnel(dq)
    chart_02_tz_and_refund_lag(dq)
    chart_03_margin_waterfall(ar)
    chart_04_city_economics(ar)
    chart_05_hour_band_sla(ar)
    chart_06_experiment_effects(ar)
    chart_07_novelty_curve(ar)
    chart_08_bonus_spillover_forecast(ar)
    chart_09_cfo_counterfactual(ar)
    print("VERDICT: PASS — All 9 charts generated in outputs/charts/.")


if __name__ == "__main__":
    main()
