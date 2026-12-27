-- =============================================================================
-- 03_gold_star_schema.sql
-- Layer: GOLD (Lean Kimball Star Schema + Dynamic Semantic View)
-- Senior DE Rationale:
--   - Strict grain separation:
--       * gold.fact_orders        -> 1 row per DELIVERED order (atomic facts only!)
--       * gold.fact_store_nights  -> 1 row per (night_enabled store x post-launch night)
--   - NO redundant dimension attributes stored in facts (no city, hour_band,
--     is_night, week_num, is_post_launch, or experiment_group in fact_orders).
--   - NO hardcoded derived economics or cost parameters in fact_orders; those
--     live in gold.dim_cost_params + gold.dim_hour_cost and are calculated
--     dynamically in gold.vw_orders_analytics (zero stale numbers if CFO changes
--     packaging, gross margin, or night store cost assumptions!).
--   - Atomic SLA facts (promised_minutes, delivered_minutes) are retained so
--     delay distributions and SLA what-ifs can be queried directly.
--   - refund_amount is stored non-negative (>= 0) to prevent double-negative bugs.
-- =============================================================================

-- Dimension 1: Customers (merges 1:1 customers + experiment_assignment)
CREATE OR REPLACE TABLE gold.dim_customers AS
SELECT
    c.customer_id,
    c.city,
    c.signup_date,
    e.experiment_group,
    e.assigned_at
FROM bronze.customers_raw c
INNER JOIN bronze.experiment_assignment_raw e
    ON c.customer_id = e.customer_id;

-- Dimension 2: Stores (owns canonical fulfillment city & night_enabled flag)
CREATE OR REPLACE TABLE gold.dim_stores AS
SELECT
    store_id,
    city,
    night_enabled
FROM bronze.stores_raw;

-- Dimension 3: Riders
CREATE OR REPLACE TABLE gold.dim_riders AS
SELECT
    rider_id,
    city
FROM bronze.riders_raw;

-- Dimension 4: Cost Parameters (single source of truth from cost_sheet.json)
CREATE OR REPLACE TABLE gold.dim_cost_params (
    param_name VARCHAR PRIMARY KEY,
    param_value DOUBLE NOT NULL,
    notes VARCHAR
);

INSERT INTO gold.dim_cost_params
SELECT 'gross_margin_on_goods', gross_margin_on_goods,
       'Share of (GMV - discount) retained as gross margin before delivery fee'
FROM bronze.cost_sheet_raw
UNION ALL
SELECT 'packaging_cost_per_order', packaging_cost_per_order,
       'Variable packaging cost per delivered order (INR)'
FROM bronze.cost_sheet_raw
UNION ALL
SELECT 'night_store_cost_per_store_per_night_inr', night_store_cost_per_store_per_night_inr,
       'Fixed nightly store operating cost for night_enabled stores (INR)'
FROM bronze.cost_sheet_raw;

-- Dimension 5: Hour & Hourly Rider Cost (owns hour_band & is_night)
CREATE OR REPLACE TABLE gold.dim_hour_cost AS
SELECT
    hour AS hour_ist,
    CASE
        WHEN hour BETWEEN 0 AND 3   THEN '00-03 Night'
        WHEN hour BETWEEN 4 AND 5   THEN '04-05 Closed'
        WHEN hour BETWEEN 6 AND 11  THEN '06-11 Morning'
        WHEN hour BETWEEN 12 AND 16 THEN '12-16 Afternoon'
        WHEN hour BETWEEN 17 AND 21 THEN '17-21 Evening'
        WHEN hour BETWEEN 22 AND 23 THEN '22-23 Late Evening'
    END AS hour_band,
    (hour BETWEEN 0 AND 3) AS is_night,
    rider_cost_per_order
FROM bronze.cost_rider_by_hour_raw
ORDER BY hour;

-- Dimension 6: Date (covers W1..W16 Mon-Sun + 2026-11-23 refund spillover day)
CREATE OR REPLACE TABLE gold.dim_date AS
WITH spine AS (
    SELECT CAST(d AS DATE) AS date_ist
    FROM generate_series(DATE '2026-08-03', DATE '2026-11-23', INTERVAL 1 DAY) AS t(d)
)
SELECT
    date_ist,
    (DATEDIFF('day', DATE '2026-08-03', date_ist) // 7 + 1)::INTEGER AS week_num,
    DATE '2026-08-03' + (((DATEDIFF('day', DATE '2026-08-03', date_ist) // 7) * 7)::INTEGER) AS week_start,
    EXTRACT(ISODOW FROM date_ist)::INTEGER AS day_of_week, -- 1=Mon .. 7=Sun
    STRFTIME(date_ist, '%a') AS day_name,
    (EXTRACT(ISODOW FROM date_ist) IN (6, 7)) AS is_weekend,
    (date_ist >= DATE '2026-09-28') AS is_post_launch,
    (date_ist <= DATE '2026-11-22') AS is_operating_day
FROM spine
ORDER BY date_ist;

-- Fact 1: Delivered Orders (lean atomic grain: 14 columns, 0 redundant dims!)
CREATE OR REPLACE TABLE gold.fact_orders AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.event_date_ist AS order_date_ist,
    o.event_hour_ist AS hour_ist,
    o.created_at_ist,
    o.promo_code,
    o.gmv,
    o.discount,
    o.delivery_fee,
    COALESCE(r.refund_amount, 0.0) AS refund_amount,
    o.promised_minutes,
    o.delivered_minutes
FROM silver.order_events o
LEFT JOIN silver.refunds r
    ON o.order_id = r.order_id
WHERE o.status = 'DELIVERED';

-- Fact 2: Store-Nights Spine (includes 0-order store-nights structurally!)
CREATE OR REPLACE TABLE gold.fact_store_nights AS
WITH night_order_counts AS (
    SELECT
        f.store_id,
        f.order_date_ist AS date_ist,
        COUNT(*)::INTEGER AS night_orders
    FROM gold.fact_orders f
    INNER JOIN gold.dim_hour_cost h ON f.hour_ist = h.hour_ist
    INNER JOIN gold.dim_date d      ON f.order_date_ist = d.date_ist
    WHERE h.is_night = TRUE
      AND d.is_post_launch = TRUE
      AND d.is_operating_day = TRUE
    GROUP BY 1, 2
),
fixed_cost AS (
    SELECT param_value AS cost_inr
    FROM gold.dim_cost_params
    WHERE param_name = 'night_store_cost_per_store_per_night_inr'
)
SELECT
    s.store_id,
    d.date_ist,
    COALESCE(n.night_orders, 0)::INTEGER AS night_orders,
    fc.cost_inr AS fixed_night_cost
FROM gold.dim_stores s
CROSS JOIN gold.dim_date d
CROSS JOIN fixed_cost fc
LEFT JOIN night_order_counts n
    ON s.store_id = n.store_id
   AND d.date_ist = n.date_ist
WHERE s.night_enabled = TRUE
  AND d.is_post_launch = TRUE
  AND d.is_operating_day = TRUE
ORDER BY s.store_id, d.date_ist;

-- Semantic View: Enriched Orders with Dynamic Unit Economics
CREATE OR REPLACE VIEW gold.vw_orders_analytics AS
WITH params AS (
    SELECT
        MAX(CASE WHEN param_name = 'gross_margin_on_goods' THEN param_value END) AS gm_pct,
        MAX(CASE WHEN param_name = 'packaging_cost_per_order' THEN param_value END) AS pkg_cost
    FROM gold.dim_cost_params
)
SELECT
    f.order_id,
    f.customer_id,
    f.store_id,
    f.rider_id,
    f.order_date_ist,
    f.hour_ist,
    f.created_at_ist,
    -- Dimension context (resolved dynamically, zero duplication in fact_orders)
    s.city,
    s.night_enabled,
    c.signup_date,
    c.experiment_group,
    h.hour_band,
    h.is_night,
    d.week_num,
    d.week_start,
    d.day_name,
    d.is_weekend,
    d.is_post_launch,
    COALESCE(f.promo_code, 'NONE') AS promo_code,
    -- Atomic & derived GMV / SLA
    f.gmv,
    f.refund_amount,
    (f.refund_amount > 0) AS is_refunded,
    (f.gmv - f.refund_amount) AS net_gmv,
    f.discount,
    f.delivery_fee,
    f.promised_minutes,
    f.delivered_minutes,
    (f.delivered_minutes - f.promised_minutes) AS delay_minutes,
    (f.delivered_minutes <= f.promised_minutes) AS is_on_time,
    -- Dynamic Unit Economics (official cost_sheet.json formula)
    (p.gm_pct * (f.gmv - f.discount) + f.delivery_fee) AS net_revenue,
    h.rider_cost_per_order AS rider_cost,
    p.pkg_cost AS packaging_cost,
    CASE
        WHEN h.is_night AND d.is_post_launch AND sn.night_orders > 0
            THEN sn.fixed_night_cost / sn.night_orders
        ELSE 0.0
    END AS allocated_night_store_cost,
    (p.gm_pct * (f.gmv - f.discount) + f.delivery_fee)
        - h.rider_cost_per_order
        - p.pkg_cost
        - CASE
            WHEN h.is_night AND d.is_post_launch AND sn.night_orders > 0
                THEN sn.fixed_night_cost / sn.night_orders
            ELSE 0.0
          END AS contribution_margin,
    -- Sensitivity 1: Gross margin clawback on refunded GMV (22% of refund lost)
    (p.gm_pct * (f.gmv - f.refund_amount - f.discount) + f.delivery_fee)
        - h.rider_cost_per_order
        - p.pkg_cost
        - CASE
            WHEN h.is_night AND d.is_post_launch AND sn.night_orders > 0
                THEN sn.fixed_night_cost / sn.night_orders
            ELSE 0.0
          END AS cm_refund_margin_adj,
    -- Sensitivity 2: Full unrecovered cash refund impact (100% of refund lost)
    (p.gm_pct * (f.gmv - f.discount) + f.delivery_fee)
        - f.refund_amount
        - h.rider_cost_per_order
        - p.pkg_cost
        - CASE
            WHEN h.is_night AND d.is_post_launch AND sn.night_orders > 0
                THEN sn.fixed_night_cost / sn.night_orders
            ELSE 0.0
          END AS cm_refund_full_adj
FROM gold.fact_orders f
INNER JOIN gold.dim_stores s     ON f.store_id = s.store_id
INNER JOIN gold.dim_customers c  ON f.customer_id = c.customer_id
INNER JOIN gold.dim_hour_cost h  ON f.hour_ist = h.hour_ist
INNER JOIN gold.dim_date d       ON f.order_date_ist = d.date_ist
CROSS JOIN params p
LEFT JOIN gold.fact_store_nights sn
    ON f.store_id = sn.store_id
   AND f.order_date_ist = sn.date_ist
   AND h.is_night = TRUE
   AND d.is_post_launch = TRUE;
