"""
test_pipeline.py — Independent Verification Suite (DuckDB SQL vs Pandas)

Senior DE/DA Principle:
  Never trust a single engine's output unverified. We assert:
  1. Every SQL QA gate in sql/04_qa_checks.sql returns PASS.
  2. Star schema tables meet lean Kimball grain & column expectations.
  3. All 12 business questions recomputed INDEPENDENTLY in pure Pandas directly
     from raw CSV/JSON match DuckDB SQL outputs within 0.01 (counts exact).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "zippto.duckdb"
DATA_DIR = ROOT / "dataset"


@pytest.fixture(scope="module")
def con():
    assert DB_PATH.exists(), "Run `python src/build_pipeline.py` first."
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def q_sql():
    text = (ROOT / "sql" / "05_twelve_questions.sql").read_text(encoding="utf-8")
    pattern = re.compile(r"-- \[(Q\d+)\][^\n]*\n(.*?)(?=\n-- \[Q\d+\]|\Z)", re.S)
    matches = {k: v.strip().rstrip(";") for k, v in pattern.findall(text)}
    assert len(matches) == 12, f"Expected 12 queries, found {len(matches)}"
    return matches


@pytest.fixture(scope="module")
def pandas_clean():
    """Completely independent raw CSV/JSON -> cleaned DataFrame pipeline in Pandas."""
    o = pd.read_csv(DATA_DIR / "orders.csv", low_memory=False)
    cust = pd.read_csv(DATA_DIR / "customers.csv")
    exp = pd.read_csv(DATA_DIR / "experiment_assignment.csv")
    stores = pd.read_csv(DATA_DIR / "stores.csv")
    rh = pd.read_csv(DATA_DIR / "cost_rider_by_hour.csv")
    cs = json.loads((DATA_DIR / "cost_sheet.json").read_text(encoding="utf-8"))

    city_map = {
        "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
        "mumbai": "Mumbai", "bombay": "Mumbai",
        "gurugram": "Gurugram", "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    }
    raw_utc_rows = int(((o["source_system"] == "legacy_pos") | (o["created_at"].str.endswith("Z"))).sum())
    o["city_clean"] = o["city"].str.strip().str.lower().map(city_map)
    assert o["city_clean"].isna().sum() == 0

    is_utc = (o["source_system"] == "legacy_pos") | (o["created_at"].str.endswith("Z"))
    ts_ist = pd.Series(pd.NaT, index=o.index, dtype="datetime64[ns]")
    ts_ist.loc[~is_utc] = pd.to_datetime(o.loc[~is_utc, "created_at"])
    ts_ist.loc[is_utc] = (
        pd.to_datetime(o.loc[is_utc, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    o["ts_ist"] = ts_ist
    o["src_rank"] = np.where(o["source_system"] == "app", 0, 1)
    o = o.sort_values(["order_id", "src_rank", "created_at", "city"])
    dup_total = int(o.duplicated("order_id").sum())
    dedup = o.drop_duplicates("order_id", keep="first")
    clean = dedup[~dedup["is_test"]].copy()

    deliv = clean[clean["status"] == "DELIVERED"].copy()
    ref = clean[clean["status"] == "REFUNDED"].copy()
    ref["parent_id"] = ref["order_id"].str.replace(r"-R$", "", regex=True)
    ref_agg = ref.groupby("parent_id")["gmv"].apply(lambda s: float(-s.sum())).rename("refund_amount")

    deliv = deliv.merge(ref_agg, left_on="order_id", right_index=True, how="left")
    deliv["refund_amount"] = deliv["refund_amount"].fillna(0.0)
    deliv["net_gmv"] = deliv["gmv"] - deliv["refund_amount"]
    deliv["hour_ist"] = deliv["ts_ist"].dt.hour
    deliv["date_ist"] = deliv["ts_ist"].dt.date
    deliv["is_night"] = deliv["hour_ist"].between(0, 3)
    deliv["is_post_launch"] = deliv["ts_ist"] >= pd.Timestamp("2026-09-28")
    deliv["is_on_time"] = deliv["delivered_minutes"] <= deliv["promised_minutes"]

    deliv = deliv.merge(rh, left_on="hour_ist", right_on="hour", how="left")
    deliv = deliv.merge(stores[["store_id", "city", "night_enabled"]], on="store_id", suffixes=("", "_store"))
    deliv = deliv.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    deliv["net_revenue"] = cs["gross_margin_on_goods"] * (deliv["gmv"] - deliv["discount"]) + deliv["delivery_fee"]
    deliv["packaging_cost"] = cs["packaging_cost_per_order"]

    # Explicit store-night spine for night fixed cost
    ne_stores = stores[stores["night_enabled"]]["store_id"].tolist()
    dates = pd.date_range("2026-09-28", "2026-11-22").date
    spine = pd.MultiIndex.from_product([ne_stores, dates], names=["store_id", "date_ist"]).to_frame(index=False)
    spine = spine.merge(stores[["store_id", "city"]], on="store_id")
    spine["fixed_cost"] = cs["night_store_cost_per_store_per_night_inr"]

    return {
        "deliv": deliv,
        "spine": spine,
        "exp": exp,
        "cust": cust,
        "dup_total": dup_total,
        "raw_utc_rows": raw_utc_rows,
    }


def test_all_sql_qa_checks_pass(con):
    cwd = Path.cwd()
    os.chdir(ROOT)
    try:
        qa_sql = (ROOT / "sql" / "04_qa_checks.sql").read_text(encoding="utf-8")
        df = con.execute(qa_sql).fetchdf()
    finally:
        os.chdir(cwd)
    assert len(df) >= 15
    failed = df[df["status"] != "PASS"]
    assert failed.empty, f"Failed QA checks:\n{failed.to_string(index=False)}"


def test_lean_kimball_fact_columns(con):
    cols = [r[0] for r in con.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'gold' AND table_name = 'fact_orders'
        ORDER BY ordinal_position
    """).fetchall()]
    assert cols == [
        "order_id", "customer_id", "store_id", "rider_id",
        "order_date_ist", "hour_ist", "created_at_ist", "promo_code",
        "gmv", "discount", "delivery_fee", "refund_amount",
        "promised_minutes", "delivered_minutes",
    ]
    # Explicitly confirm removed bloated columns are gone from fact_orders
    for banned in ["city", "hour_band", "is_night", "week_num", "is_post_launch", "experiment_group", "net_revenue", "contribution_margin", "is_on_time"]:
        assert banned not in cols

    sn_cols = [r[0] for r in con.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'gold' AND table_name = 'fact_store_nights'
        ORDER BY ordinal_position
    """).fetchall()]
    assert sn_cols == ["store_id", "date_ist", "night_orders", "fixed_night_cost"]


def test_q1_to_q12_sql_matches_pandas(con, q_sql, pandas_clean):
    d = pandas_clean["deliv"]
    post = d[d["is_post_launch"]]
    spine = pandas_clean["spine"]
    exp = pandas_clean["exp"]

    # Q1: Delivered orders all 16 weeks
    assert int(con.execute(q_sql["Q1"]).fetchone()[0]) == len(d)

    # Q2: Net GMV by city since launch, ranked
    df2 = con.execute(q_sql["Q2"]).fetchdf()
    pd2 = post.groupby("city_store")["net_gmv"].sum().sort_values(ascending=False)
    for row in df2.itertuples():
        assert abs(row.net_gmv - pd2.loc[row.city]) < 0.01

    # Q3: Night share %
    df3 = con.execute(q_sql["Q3"]).fetchdf().iloc[0]
    pd3_pct = 100.0 * post["is_night"].mean()
    assert abs(df3["night_order_share_pct"] - round(pd3_pct, 4)) < 1e-4

    # Q4: AOV night & day
    df4 = con.execute(q_sql["Q4"]).fetchdf().set_index("period")
    assert abs(df4.loc["Night (00:00-04:00 IST)", "aov_gmv"] - post.loc[post["is_night"], "gmv"].mean()) < 0.01
    assert abs(df4.loc["Day (Other Hours)", "aov_gmv"] - post.loc[~post["is_night"], "gmv"].mean()) < 0.01

    # Q5: On-time %
    df5 = con.execute(q_sql["Q5"]).fetchdf().set_index("period")
    assert abs(df5.loc["Night (00:00-04:00 IST)", "on_time_pct"] - 100 * post.loc[post["is_night"], "is_on_time"].mean()) < 0.01
    assert abs(df5.loc["Day (Other Hours)", "on_time_pct"] - 100 * post.loc[~post["is_night"], "is_on_time"].mean()) < 0.01

    # Q6: Contribution margin per order (incl. zero-order store-nights)
    df6 = con.execute(q_sql["Q6"]).fetchdf().set_index("period")
    nt = post[post["is_night"]]
    dy = post[~post["is_night"]]
    pd_night_cm = (nt["net_revenue"].sum() - nt["rider_cost_per_order"].sum() - nt["packaging_cost"].sum() - spine["fixed_cost"].sum()) / len(nt)
    pd_day_cm = (dy["net_revenue"].sum() - dy["rider_cost_per_order"].sum() - dy["packaging_cost"].sum()) / len(dy)
    assert abs(df6.loc["Night (00:00-04:00 IST)", "contribution_margin_per_order"] - pd_night_cm) < 0.01
    assert abs(df6.loc["Day (Other Hours)", "contribution_margin_per_order"] - pd_day_cm) < 0.01

    # Q7: Most negative city CM per night order
    df7 = con.execute(q_sql["Q7"]).fetchdf()
    pd_city = {}
    for city, g in nt.groupby("city_store"):
        fc = spine.loc[spine["city"] == city, "fixed_cost"].sum()
        pd_city[city] = (g["net_revenue"].sum() - g["rider_cost_per_order"].sum() - g["packaging_cost"].sum() - fc) / len(g)
    assert df7.iloc[0]["city"] == min(pd_city, key=pd_city.get)
    for row in df7.itertuples():
        assert abs(row.cm_per_night_order - pd_city[row.city]) < 0.01

    # Q8: Night repeat rate
    df8 = con.execute(q_sql["Q8"]).fetchdf().iloc[0]
    cnt_cust = nt.groupby("customer_id").size()
    pd_rep = 100.0 * (cnt_cust >= 2).mean()
    assert int(df8["night_customers"]) == len(cnt_cust)
    assert abs(df8["night_repeat_rate_pct"] - pd_rep) < 0.01

    # Q9: Refund rate (GMV)
    df9 = con.execute(q_sql["Q9"]).fetchdf().set_index("period")
    assert abs(df9.loc["Night (00:00-04:00 IST)", "refund_rate_gmv_pct"] - 100 * nt["refund_amount"].sum() / nt["gmv"].sum()) < 0.01
    assert abs(df9.loc["Day (Other Hours)", "refund_rate_gmv_pct"] - 100 * dy["refund_amount"].sum() / dy["gmv"].sum()) < 0.01

    # Q10: Duplicates removed
    df10 = con.execute(q_sql["Q10"]).fetchdf().iloc[0]
    assert int(df10["total_dup_order_id_rows_order_a"]) == pandas_clean["dup_total"]

    # Q11: Raw UTC rows
    df11 = con.execute(q_sql["Q11"]).fetchdf().iloc[0]
    assert int(df11["raw_rows_in_utc"]) == pandas_clean["raw_utc_rows"]

    # Q12: Experiment ITT night orders per assigned user & % lift
    df12 = con.execute(q_sql["Q12"]).fetchdf().set_index("experiment_group")
    nt_cnt = nt.groupby("customer_id").size()
    u = exp.copy()
    u["n"] = u["customer_id"].map(nt_cnt).fillna(0)
    mu_free = u.loc[u["experiment_group"] == "free_delivery", "n"].mean()
    mu_ctrl = u.loc[u["experiment_group"] == "control", "n"].mean()
    lift = 100.0 * (mu_free / mu_ctrl - 1.0)
    assert abs(df12.loc["free_delivery", "night_orders_per_assigned_user"] - mu_free) < 1e-5
    assert abs(df12.loc["control", "night_orders_per_assigned_user"] - mu_ctrl) < 1e-5
    assert abs(df12.loc["free_delivery", "lift_pct_free_vs_control"] - lift) < 0.01
