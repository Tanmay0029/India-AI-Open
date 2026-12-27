# Submission & Deployment Checklist (Closes Sun 27 Dec 2026, 11:59 PM IST)

## 1. Copy-Paste GitHub Push Commands
> Make sure you create a **brand-new PUBLIC GitHub repo** (created after **21 Dec 2026, 12:00 AM**). Note: `dataset/orders.csv` is ~35 MB, well under GitHub's 100 MB single-file limit.

```powershell
# Inside "c:\Users\user\Desktop\Accio Job task"
git init -b main
git add .
git status   # confirm data/zippto.duckdb is ignored and outputs/Zippto_Night_Owl_Report.pdf is staged!
git commit -m "feat: Zippto Night Owl ETL, star schema, analytics, PDF report & Streamlit dashboard"

# Replace <YOUR_USER>/<YOUR_REPO> with your new PUBLIC GitHub repo URL
git remote add origin https://github.com/<YOUR_USER>/<YOUR_REPO>.git
git push -u origin main
```

---

## 2. Deploy Live Public Dashboard on Streamlit Community Cloud (Free, Zero Login!)
1. Go to **https://share.streamlit.io** and sign in with GitHub.
2. Click **Create app** → **Yup, I have an app**.
3. Select:
   - **Repository:** `<YOUR_USER>/<YOUR_REPO>`
   - **Branch:** `main`
   - **Main file path:** `app/streamlit_app.py`
4. Click **Deploy!** (Takes ~60–90 seconds; boots directly from compact `data/processed/*.parquet` files — no secrets or API keys required!).
5. Make sure app visibility is set to **Public** (Settings → Sharing → Public).
6. Paste the live `https://...streamlit.app` URL into the submission form **and** into `README.md`.

---

## 3. Public Report Link
Commit `outputs/Zippto_Night_Owl_Report.pdf` to your public repo, then use either:
- Direct GitHub view link: `https://github.com/<YOUR_USER>/<YOUR_REPO>/blob/main/outputs/Zippto_Night_Owl_Report.pdf`
- *(Optional backup)* Upload the same PDF to Google Drive with **"Anyone with the link can view"** if you want a PDF viewer link too.

---

## 4. Portal Field: "What you built, in 3 lines" (≤ 600 chars — copy-paste ready!)

> **Exact character count check:** `542 / 600` characters!

```text
Built an end-to-end DuckDB analytics pipeline (Bronze→Silver→Gold lean Kimball star schema, 20/20 QA checks, Pandas cross-verified) resolving UTC/IST mix, 3,702 cross-system dupes, QA orders, and +6h-lagged -R refunds to answer all 12 Zippto questions and evaluate the free-delivery A/B test. Includes a public Streamlit dashboard with City→Store→Store-Night drill-down, margin simulator, and SQL Ask-the-Data chat, plus a 1-page CFO memo. Next: end ₹0 waiver, test ₹550+ min-basket promo, and pilot 2-hub consolidation in Gurugram/Hyderabad.
```

---

## 5. Pre-Submit Incognito Verification Checklist
- [ ] GitHub repo is **Public** and created **after 21 Dec 2026, 12 AM**
- [ ] Live Streamlit dashboard opens in an **Incognito window** with **zero login prompt**, filters update KPIs live
- [ ] Report PDF opens in an **Incognito window** with **zero login prompt**
- [ ] Report answers **all 12 business questions** with exact queries
- [ ] **CFO memo** is **exactly Page 1** inside the report PDF
- [ ] SQL queries in `sql/05_twelve_questions.sql` match every number in the PDF & dashboard

---

## 6. AI Interview / Walkthrough Defense Cheat Sheet
1. **A cleaning decision:** *"We converted `legacy_pos` UTC timestamps to IST **before** deduplicating on `order_id`, which caught **3,702** duplicates instead of only **1,133** exact-row matches (`2,569` cross-system/casing dupes missed by `DISTINCT *`). We also caught that every `-R` refund is stamped **+6.0 hours** after its parent order — bucketing naively flips **4,303** refunds between day and night!"*
2. **How you computed margin:** *"We kept `gold.fact_orders` lean (14 atomic columns, no derived margins) and computed economics in `gold.vw_orders_analytics`: `0.22 × (GMV − discount) + delivery_fee − rider − ₹7 packaging − allocated night store cost`. Fixed cost (`16 stores × 56 nights × ₹2,300 = ₹20.61L`) comes from a full cross-join `fact_store_nights` spine so zero-order store-nights are never dropped. Night CM is **−₹21.52/order** (**−₹24.36** with 22% refund margin clawback; **−₹34.44** full unrecovered refund) — driven by store fixed cost in Gurugram/Hyderabad (22.6–23.4 ord/night vs 37.1 breakeven at ₹25 fee)."*
3. **Could the experiment result be wrong?** *"Three real checks: (a) **Novelty bias** — pooled lift is +14.85%, yet weekly lift decayed linearly from **+36.6% (W9)** to **−0.03% (W16)** (`p = 0.0022`). (b) **Pre-launch balance** — `pre_any_order_rate` differed slightly (`86.8% vs 85.8%, p = 0.0017`), though covariate-adjusted OLS gave **+0.0967 vs +0.0966** (unchanged!). (c) **Finite horizon & churn** — 8 weeks can't rule out multi-quarter habit compounding, and hub consolidation assumes strong catchment retention (we put a 75% retention exit gate on the 30-day pilot)."*
