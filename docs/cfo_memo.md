# MEMORANDUM — ZIPPTO NIGHT OWL

**TO:** CFO & Growth Lead  
**FROM:** Data Analytics & Engineering  
**DATE:** December 26, 2026  
**DATA WINDOW:** Weeks 9–16 post-launch (28 Sep – 22 Nov 2026 IST; 16-week total baseline Aug 3 – Nov 22)

---

## Decision

**Keep Night Owl, end free delivery immediately, and consolidate low-volume cities.**

Do **not** shut down midnight–4 AM delivery outright — and do **not** subsidize it with a blanket free-delivery waiver.

1. **End the ₹25 free-delivery waiver immediately.** Its headline +14.85% lift was a novelty effect that decayed to **−0.03% by Week 16**, burning **₹198.51 per incremental order**.
2. **Retire flat `NIGHT15`.** Redeemed night orders lose **₹32.91/order** vs **₹19.00/order** without promo. Replace with a **₹550+ minimum-basket coupon** to lift AOV toward breakeven.
3. **Adopt a tiered city footprint:** Keep all 4 night stores in **Bengaluru** and **Mumbai** at a ₹25 fee (profitable at steady state), and pilot consolidating **Gurugram & Hyderabad from 4 → 2 night hubs** for 30 days (pause night there if retention drops below 75%).

---

## Snapshot KPIs (Post-Launch W9–W16)

| Metric | Value | Context |
|---|---:|---|
| **Night CM / Order** | **−₹21.52** | vs Day **+₹97.17/order** |
| **8-Week Night Loss** | **−₹6.32 L** | 29,343 night orders (16.89% share) |
| **Free-Delivery Lift Decay** | **+36.6% → −0.03%** | W9 to W16 slope **−4.26 pp/wk** (`p = 0.0022, R² = 0.81`) |
| **Tiered Plan 8-Week Upside\*** | **+₹2.11 L** | **+₹8.43 L swing** vs status quo (assuming 100% hub retention) |

---

## Three Pieces of Evidence

1. **Nights burn cash because of store-night fixed cost & low city density — not broken variable economics.**  
   Across 29,343 delivered night orders, net revenue is **₹113.71/order** vs ₹58 rider + ₹7 packaging = **+₹48.71 marginal contribution/order**. Adding **₹70.23/order** of fixed store overhead (16 stores × 56 nights × ₹2,300 = **₹20.61 L**) drives CM down to **−₹21.52/order** (**−₹24.36** with 22% refund-margin clawback; **−₹34.44** under full unrecovered refund). At the ₹25 control fee (breakeven **~37.1 orders/store-night**), **Bengaluru (45.0/night)** and **Mumbai (40.1/night)** clear breakeven, whereas **Gurugram (23.4)** and **Hyderabad (22.6)** absorb **₹98–₹102/order** in fixed store overhead alone (**84%** of all night losses: ₹5.29 L of ₹6.32 L).

2. **Free delivery's +14.85% lift was a temporary novelty effect that vanished by Week 16 — at a brutal cost.**  
   On 42,000 randomized users (`SRM χ² = 0.91, p = 0.339`), free delivery increased night orders/assigned user from **0.6501** to **0.7467** (+14.85%, bootstrap 95% CI `[+0.066, +0.127]`, `p < 0.001`), but did **not** expand reach (conversion 21.53% vs 21.18%, `p = 0.377`). Weekly lift collapsed linearly from **+36.6% (W9)** → **+27.2% (W10)** → **+12.0% (W11)** → **−0.03% (W16)** (`p = 0.0022`). Free delivery destroyed **₹19.17/assigned user** (**−₹4.04 L** incremental CM for +2,038 orders = **−₹198.51 per incremental order**).

3. **Late-night repeat is strong (85.7%) — but daytime spillover does NOT rescue night losses.**  
   Of 8,968 night buyers, **7,687 (85.72%)** ordered 2+ times, confirming sticky night demand. However, the causal Difference-in-Differences test on daytime orders shows **no statistically significant habit lift** (`+0.039 day orders/user, p = 0.125, 95% CI [-0.011, +0.089]`), and even with daytime CM's borderline shift (`+₹7.18, Welch p = 0.014, MWU p = 0.097`), **total 24-hour CM is still −₹14.16/assigned user (`p < 0.001`)**. At status quo, our backtested Holt-Winters forecast (MAPE **3.14%**) projects **14,142 orders** and another **−₹3.09 L loss** in W17–W20.

---

## 8-Week Steady-State Counterfactual (₹25 Control-Fee Run Rate)

| City | Ord/SN @₹25 | B/E Ord/SN | Actual 8w CM | ₹25 Fee (4 st) | ₹25 NoPromo | 2 Hubs (G/H)\* | Recommended Action |
|---|---:|---:|---:|---:|---:|---:|---|
| Bengaluru | 42.6 | 37.2 | −₹17,816 | +₹75,400 | +₹98,325 | — | Keep 4 stores, ₹25, no `NIGHT15` |
| Mumbai | 36.7 | 37.1 | −₹84,422 | −₹6,135 | +₹17,949 | — | Keep 4 stores, ₹25, no `NIGHT15` |
| Gurugram | 21.1 | 37.7 | −₹265,380 | −₹226,475 | −₹217,163 | +₹40,437 | Pilot 4 → 2 hubs (`SGUR01`, `SGUR03`) |
| Hyderabad | 21.5 | 36.3 | −₹263,896 | −₹210,886 | −₹202,904 | +₹54,696 | Pilot 4 → 2 hubs (`SHYD03`, `SHYD01`) |
| **TOTAL** | — | — | **−₹631,513** | **−₹368,097** | **−₹303,792** | **+₹211,408\*** | **Tiered Plan** |

*\*Scales Control (₹25 fee) order rate by each city's assigned population; 2-hub column assumes 100% catchment retention (upper bound).*

---

## Key Risks & 30-Day Execution Plan

- **Hub consolidation churn:** Longer rider radius in Gurugram/Hyderabad could erode demand or push deliveries past the 15-min SLA. **Exit gate:** pause night in a city if 30-day hub retention < 75% or on-time drops below 70%.
- **Refund & promo elasticity:** Base CM excludes refund losses (2.72% night vs 1.81% day). Dropping `NIGHT15` saves ₹13.91/redeemed order but may trim repeat slightly — monitor weekly.
- **Experiment caveats:** 1 of 7 balance checks (`pre_any_order_rate`: 86.82% vs 85.77%, `p = 0.0017`) differed slightly; covariate-adjusted OLS yields **+0.09672 vs +0.09658** (`p = 1.6e-10`), leaving conclusions unchanged. Finite 8-week horizon cannot rule out multi-quarter habit compounding.
- **Next 30 days:** Day 1–3 end ₹0 waiver (₹25 everywhere); Day 4–7 swap flat `NIGHT15` → ₹550+ min-order coupon; Day 8–30 pilot 2-hub consolidation in Gurugram/Hyderabad; next test: ₹19 fee + ₹499 free-delivery threshold in Bengaluru/Mumbai.
