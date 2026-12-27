"""
build_pipeline.py — Reproducible Bronze -> Silver -> Gold ETL Runner (DuckDB)

Senior DE Rationale:
- Raw CSV/JSON files in dataset/ are NEVER mutated.
- Every cleaning rule lives in readable SQL under sql/ (01..03).
- Automated assertions in sql/04_qa_checks.sql gate pipeline completion:
  the build exits non-zero if ANY reconciliation or integrity check fails.
- Exports compact Parquet files under data/processed/ so the public Streamlit
  Cloud dashboard boots in <1s without committing a large DuckDB binary or
  hitting single-writer file locks.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "zippto.duckdb"
SQL_DIR = ROOT / "sql"
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUTS_DIR = ROOT / "outputs"


def run_sql_file(con: duckdb.DuckDBPyConnection, filename: str) -> None:
    sql_path = SQL_DIR / filename
    sql_text = sql_path.read_text(encoding="utf-8")
    con.execute(sql_text)
    print(f"  [OK] Executed {filename}")


def build_pipeline() -> dict:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    # Change working directory context via absolute paths not needed when run from ROOT,
    # but handle cleanly if invoked from elsewhere.
    import os
    orig_cwd = Path.cwd()
    os.chdir(ROOT)
    try:
        if DB_PATH.exists():
            DB_PATH.unlink()

        con = duckdb.connect(str(DB_PATH))
        print("=== Zippto Night Owl ETL Pipeline (Bronze -> Silver -> Gold) ===")
        run_sql_file(con, "01_bronze_load.sql")
        run_sql_file(con, "02_silver_clean.sql")
        run_sql_file(con, "03_gold_star_schema.sql")

        # Create gold.vw_experiment_user_panel from the first statement of 07_experiment.sql
        exp_sql = (SQL_DIR / "07_experiment.sql").read_text(encoding="utf-8")
        first_stmt = exp_sql.split(";")[0].strip() + ";"
        con.execute(first_stmt)
        print("  [OK] Created gold.vw_experiment_user_panel")

        # Run automated QA gate
        qa_sql = (SQL_DIR / "04_qa_checks.sql").read_text(encoding="utf-8")
        qa_df = con.execute(qa_sql).fetchdf()
        failed = qa_df[qa_df["status"] != "PASS"]
        print(f"\n=== QA Gate Results ({len(qa_df) - len(failed)}/{len(qa_df)} PASS) ===")
        print(qa_df.to_string(index=False))
        if len(failed) > 0:
            raise RuntimeError(f"QA checks FAILED:\n{failed.to_string(index=False)}")

        # Collect rich M1 audit metrics for report & visual before/after charts
        dq_steps = con.execute("SELECT * FROM silver.dq_audit_summary ORDER BY step_num").fetchdf()

        city_raw = con.execute("""
            SELECT raw_city, city_clean, COUNT(*) AS raw_rows
            FROM silver.orders_standardized
            GROUP BY 1, 2
            ORDER BY 2, 3 DESC
        """).fetchdf()

        # Hourly distribution: app vs legacy_pos raw UTC vs legacy_pos converted IST
        hourly_tz = con.execute("""
            WITH app_h AS (
                SELECT EXTRACT(HOUR FROM created_at_ist)::INT AS hour, COUNT(*) AS app_cnt
                FROM silver.orders_standardized
                WHERE NOT is_utc_raw
                GROUP BY 1
            ),
            pos_raw_h AS (
                SELECT EXTRACT(HOUR FROM TRY_CAST(raw_created_at AS TIMESTAMP))::INT AS hour, COUNT(*) AS pos_raw_cnt
                FROM silver.orders_standardized
                WHERE is_utc_raw
                GROUP BY 1
            ),
            pos_ist_h AS (
                SELECT EXTRACT(HOUR FROM created_at_ist)::INT AS hour, COUNT(*) AS pos_ist_cnt
                FROM silver.orders_standardized
                WHERE is_utc_raw
                GROUP BY 1
            ),
            hrs AS (SELECT unnest(generate_series(0, 23))::INT AS hour)
            SELECT
                h.hour,
                COALESCE(a.app_cnt, 0) AS app_cnt,
                COALESCE(r.pos_raw_cnt, 0) AS pos_raw_cnt,
                COALESCE(i.pos_ist_cnt, 0) AS pos_ist_cnt
            FROM hrs h
            LEFT JOIN app_h a ON h.hour = a.hour
            LEFT JOIN pos_raw_h r ON h.hour = r.hour
            LEFT JOIN pos_ist_h i ON h.hour = i.hour
            ORDER BY h.hour
        """).fetchdf()

        # Exact-raw vs cross-system duplicate breakdown
        dup_breakdown = con.execute("""
            WITH exact_raw AS (
                SELECT COUNT(*) - COUNT(DISTINCT (
                    order_id, customer_id, store_id, rider_id, city, created_at,
                    source_system, status, gmv, discount, delivery_fee, promo_code,
                    promised_minutes, delivered_minutes, is_test
                )) AS exact_full_row_dups
                FROM bronze.orders_raw
            )
            SELECT
                (SELECT COUNT(*) FROM bronze.orders_raw) AS raw_rows,
                (SELECT exact_full_row_dups FROM exact_raw) AS exact_full_row_dups,
                COUNT(*) FILTER (WHERE dup_rank > 1) AS total_dup_order_id_rows,
                COUNT(*) FILTER (WHERE dup_rank > 1 AND NOT is_test) AS non_test_dup_order_id_rows,
                COUNT(*) FILTER (WHERE dup_rank > 1 AND is_test) AS test_dup_order_id_rows,
                COUNT(*) FILTER (WHERE is_test) AS raw_test_rows,
                COUNT(*) FILTER (WHERE dup_rank = 1 AND is_test) AS unique_test_rows,
                COUNT(*) FILTER (WHERE is_utc_raw) AS raw_utc_rows,
                COUNT(*) FILTER (WHERE raw_city <> city_clean) AS city_rewritten_rows,
                COUNT(*) FILTER (WHERE dup_rank = 1 AND NOT is_test AND status = 'CANCELLED') AS unique_cancelled_rows,
                COUNT(*) FILTER (WHERE dup_rank = 1 AND NOT is_test AND status = 'REFUNDED') AS unique_refund_rows,
                COUNT(*) FILTER (WHERE dup_rank = 1 AND NOT is_test AND status = 'DELIVERED') AS unique_delivered_rows
            FROM silver.orders_standardized
        """).fetchdf().iloc[0].to_dict()

        # Refund +6h lag audit (comparing naive refund timestamp vs parent order timestamp)
        refund_lag = con.execute("""
            SELECT
                COUNT(*) AS total_refunds,
                MIN(DATEDIFF('minute', o.created_at_ist, r.refund_ts_ist)) / 60.0 AS min_lag_hrs,
                MEDIAN(DATEDIFF('minute', o.created_at_ist, r.refund_ts_ist)) / 60.0 AS median_lag_hrs,
                MAX(DATEDIFF('minute', o.created_at_ist, r.refund_ts_ist)) / 60.0 AS max_lag_hrs,
                COUNT(*) FILTER (WHERE (r.refund_hour_ist BETWEEN 0 AND 3) <> o.is_night) AS flips_day_night,
                COUNT(*) FILTER (WHERE o.is_post_launch = FALSE AND r.refund_date_ist >= DATE '2026-09-28') AS crosses_launch_date,
                COUNT(*) FILTER (WHERE r.refund_date_ist = DATE '2026-11-23') AS spills_to_nov23,
                COUNT(*) FILTER (WHERE o.is_post_launch = FALSE AND (r.refund_hour_ist BETWEEN 0 AND 3)) AS pre_launch_fake_night,
                ROUND(SUM(r.refund_amount), 2) AS total_refund_inr,
                COUNT(*) FILTER (WHERE ABS(r.refund_amount - o.gmv) <= 0.01) AS full_refunds,
                COUNT(*) FILTER (WHERE ABS(r.refund_amount - o.gmv) > 0.01) AS partial_refunds
            FROM silver.refunds r
            JOIN gold.vw_orders_analytics o ON r.order_id = o.order_id
        """).fetchdf().iloc[0].to_dict()

        # Refund timing comparison table (correct parent attribution vs naive refund timestamp)
        refund_timing_comp = con.execute("""
            WITH parent_attr AS (
                SELECT
                    o.is_post_launch, o.is_night,
                    COUNT(*) AS correct_cnt,
                    ROUND(SUM(r.refund_amount), 2) AS correct_gmv
                FROM silver.refunds r
                JOIN gold.vw_orders_analytics o ON r.order_id = o.order_id
                GROUP BY 1, 2
            ),
            naive_attr AS (
                SELECT
                    (r.refund_date_ist >= DATE '2026-09-28') AS is_post_launch,
                    (r.refund_hour_ist BETWEEN 0 AND 3) AS is_night,
                    COUNT(*) AS naive_cnt,
                    ROUND(SUM(r.refund_amount), 2) AS naive_gmv
                FROM silver.refunds r
                GROUP BY 1, 2
            )
            SELECT
                COALESCE(p.is_post_launch, n.is_post_launch) AS is_post_launch,
                COALESCE(p.is_night, n.is_night) AS is_night,
                COALESCE(p.correct_cnt, 0) AS correct_cnt,
                COALESCE(p.correct_gmv, 0.0) AS correct_gmv,
                COALESCE(n.naive_cnt, 0) AS naive_cnt,
                COALESCE(n.naive_gmv, 0.0) AS naive_gmv
            FROM parent_attr p
            FULL OUTER JOIN naive_attr n
                ON p.is_post_launch = n.is_post_launch AND p.is_night = n.is_night
            ORDER BY 1, 2
        """).fetchdf()

        # Check unused stores / riders
        dim_coverage = {
            "total_stores": int(con.execute("SELECT COUNT(*) FROM gold.dim_stores").fetchone()[0]),
            "active_stores": int(con.execute("SELECT COUNT(DISTINCT store_id) FROM gold.fact_orders").fetchone()[0]),
            "night_enabled_stores": int(con.execute("SELECT COUNT(*) FROM gold.dim_stores WHERE night_enabled").fetchone()[0]),
            "total_riders": int(con.execute("SELECT COUNT(*) FROM gold.dim_riders").fetchone()[0]),
            "active_riders": int(con.execute("SELECT COUNT(DISTINCT rider_id) FROM gold.fact_orders").fetchone()[0]),
            "total_customers": int(con.execute("SELECT COUNT(*) FROM gold.dim_customers").fetchone()[0]),
            "active_customers_all_16w": int(con.execute("SELECT COUNT(DISTINCT customer_id) FROM gold.fact_orders").fetchone()[0]),
            "store_nights_total": int(con.execute("SELECT COUNT(*) FROM gold.fact_store_nights").fetchone()[0]),
            "store_nights_zero_orders": int(con.execute("SELECT COUNT(*) FROM gold.fact_store_nights WHERE night_orders = 0").fetchone()[0]),
        }

        # Table & column inventory (proves lean Kimball design)
        schema_inv = con.execute("""
            SELECT table_schema, table_name, table_type,
                   (SELECT COUNT(*) FROM information_schema.columns c
                    WHERE c.table_schema = t.table_schema AND c.table_name = t.table_name) AS n_cols
            FROM information_schema.tables t
            WHERE table_schema IN ('bronze', 'silver', 'gold')
            ORDER BY table_schema, table_name
        """).fetchdf()
        schema_inv["n_rows"] = [
            int(con.execute(f"SELECT COUNT(*) FROM {r.table_schema}.{r.table_name}").fetchone()[0])
            for r in schema_inv.itertuples()
        ]

        # Export compact Parquet artifacts for Streamlit Cloud
        exports = {
            "orders_analytics.parquet": "SELECT * FROM gold.vw_orders_analytics",
            "store_nights.parquet": """
                SELECT sn.store_id, s.city, sn.date_ist, d.week_num, d.day_name,
                       d.is_weekend, sn.night_orders, sn.fixed_night_cost
                FROM gold.fact_store_nights sn
                JOIN gold.dim_stores s ON sn.store_id = s.store_id
                JOIN gold.dim_date d   ON sn.date_ist = d.date_ist
                ORDER BY sn.date_ist, sn.store_id
            """,
            "dim_customers.parquet": "SELECT * FROM gold.dim_customers",
            "dim_stores.parquet": "SELECT * FROM gold.dim_stores",
            "dim_cost_params.parquet": "SELECT * FROM gold.dim_cost_params",
            "dim_hour_cost.parquet": "SELECT * FROM gold.dim_hour_cost",
            "dim_date.parquet": "SELECT * FROM gold.dim_date",
            "dq_audit_summary.parquet": "SELECT * FROM silver.dq_audit_summary ORDER BY step_num",
            "cancellations_agg.parquet": """
                SELECT
                    s.city,
                    d.week_num,
                    d.is_post_launch,
                    h.is_night,
                    c.experiment_group,
                    COUNT(*) FILTER (WHERE o.status IN ('DELIVERED', 'CANCELLED')) AS placed_orders,
                    COUNT(*) FILTER (WHERE o.status = 'CANCELLED') AS cancelled_orders
                FROM silver.order_events o
                JOIN gold.dim_stores s    ON o.store_id = s.store_id
                JOIN gold.dim_customers c ON o.customer_id = c.customer_id
                JOIN gold.dim_hour_cost h ON o.event_hour_ist = h.hour_ist
                JOIN gold.dim_date d      ON o.event_date_ist = d.date_ist
                GROUP BY 1, 2, 3, 4, 5
            """,
        }
        print("\n=== Exporting Compact Parquet Cache ===")
        for fname, query in exports.items():
            out_path = PROCESSED_DIR / fname
            con.execute(f"COPY ({query}) TO '{out_path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
            size_mb = out_path.stat().st_size / (1024 * 1024)
            print(f"  [OK] {fname} ({size_mb:.2f} MB)")

        audit = {
            "qa_checks": qa_df.to_dict(orient="records"),
            "dq_steps": dq_steps.to_dict(orient="records"),
            "city_raw_mapping": city_raw.to_dict(orient="records"),
            "hourly_tz_check": hourly_tz.to_dict(orient="records"),
            "dup_breakdown": {k: int(v) if isinstance(v, (int,)) else v for k, v in dup_breakdown.items()},
            "refund_lag_audit": {k: float(v) if isinstance(v, float) else int(v) for k, v in refund_lag.items()},
            "refund_timing_comparison": refund_timing_comp.to_dict(orient="records"),
            "dim_coverage": dim_coverage,
            "schema_inventory": schema_inv.to_dict(orient="records"),
        }
        # Normalize numpy scalars for JSON
        audit_path = OUTPUTS_DIR / "dq_audit.json"
        audit_path.write_text(json.dumps(audit, indent=2, default=lambda x: x.item() if hasattr(x, "item") else str(x)), encoding="utf-8")
        print(f"\n  [OK] Wrote {audit_path.relative_to(ROOT)}")

        con.close()
        return audit
    finally:
        os.chdir(orig_cwd)


if __name__ == "__main__":
    try:
        build_pipeline()
        print("\nVERDICT: PASS — ETL pipeline built and all QA assertions passed.")
    except Exception as exc:
        print(f"\nVERDICT: FAIL — {exc}", file=sys.stderr)
        sys.exit(1)
