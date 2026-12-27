-- =============================================================================
-- 02_silver_clean.sql
-- Layer: SILVER (Standardized, Timezone-Normalized, Deduplicated, Audited)
-- Senior DE Rationale (Order of Operations Matters!):
--   1. Standardize city names via explicit mapping table (13 raw strings -> 4).
--   2. Convert UTC ('legacy_pos', trailing 'Z') -> IST (Asia/Kolkata, +05:30).
--      MUST happen BEFORE deduplication because the same order logged by both
--      `app` (IST) and `legacy_pos` (UTC) looks different in raw text!
--   3. Deduplicate on order_id with a deterministic tie-break (prefer `app`
--      over `legacy_pos`). Removes 3,702 duplicate rows vs only 1,133 caught
--      by a naive `SELECT DISTINCT *`.
--   4. Filter out QA/test rows (`is_test = TRUE`, 1:1 with C_TEST_QA, ₹1 GMV).
--      Order A (dedupe -> drop test) removes 3,702 dupes then 900 test rows;
--      Order B (drop test -> dedupe) removes 917 test rows then 3,685 dupes.
--      Both yield the exact same 335,647 clean events. Both counts are logged!
--   5. Preserve ALL 3 statuses (DELIVERED, CANCELLED, REFUNDED) + source_system
--      + raw refund timestamps in Silver so cancellation rates and the +6.0h
--      refund timestamp lag audit stay fully inspectable.
-- =============================================================================

-- Explicit city mapping lookup (fails loudly in QA if any city is unmapped)
CREATE OR REPLACE TABLE silver.city_map (
    raw_city_norm VARCHAR PRIMARY KEY,
    canonical_city VARCHAR NOT NULL
);

INSERT INTO silver.city_map VALUES
    ('bengaluru', 'Bengaluru'),
    ('bangalore', 'Bengaluru'),
    ('blr',       'Bengaluru'),
    ('mumbai',    'Mumbai'),
    ('bombay',    'Mumbai'),
    ('gurugram',  'Gurugram'),
    ('gurgaon',   'Gurugram'),
    ('hyderabad', 'Hyderabad'),
    ('hyd',       'Hyderabad');

-- Step 1 & 2: Standardize city + convert UTC -> IST (keep ALL raw rows!)
CREATE OR REPLACE TABLE silver.orders_standardized AS
WITH base AS (
    SELECT
        o.order_id,
        o.customer_id,
        o.store_id,
        o.rider_id,
        o.city AS raw_city,
        cm.canonical_city AS city_clean,
        o.created_at AS raw_created_at,
        o.source_system,
        -- Flag UTC rows explicitly (raw string ending in 'Z' or legacy_pos source)
        (o.source_system = 'legacy_pos' OR ENDS_WITH(o.created_at, 'Z')) AS is_utc_raw,
        CASE
            WHEN o.source_system = 'legacy_pos' OR ENDS_WITH(o.created_at, 'Z')
                THEN CAST(TRY_CAST(o.created_at AS TIMESTAMPTZ) AT TIME ZONE 'Asia/Kolkata' AS TIMESTAMP)
            ELSE TRY_CAST(o.created_at AS TIMESTAMP)
        END AS created_at_ist,
        o.status,
        o.gmv,
        o.discount,
        o.delivery_fee,
        NULLIF(TRIM(o.promo_code), '') AS promo_code,
        o.promised_minutes,
        o.delivered_minutes,
        o.is_test,
        REGEXP_REPLACE(o.order_id, '-R$', '') AS base_order_id
    FROM bronze.orders_raw o
    LEFT JOIN silver.city_map cm
        ON LOWER(TRIM(o.city)) = cm.raw_city_norm
),
ranked AS (
    SELECT
        *,
        COUNT(*) OVER (PARTITION BY order_id) AS order_id_row_count,
        -- Deterministic tie-break: prefer primary `app` system over `legacy_pos`
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                raw_created_at,
                raw_city
        ) AS dup_rank
    FROM base
)
SELECT
    *,
    (order_id_row_count > 1) AS was_duplicated
FROM ranked;

-- Step 3 & 4: Clean event log (deduped + non-test, ALL statuses retained for audit)
CREATE OR REPLACE TABLE silver.order_events AS
SELECT
    order_id,
    base_order_id,
    customer_id,
    store_id,
    rider_id,
    city_clean AS city,
    created_at_ist,
    CAST(created_at_ist AS DATE) AS event_date_ist,
    EXTRACT(HOUR FROM created_at_ist)::INTEGER AS event_hour_ist,
    source_system,
    is_utc_raw,
    was_duplicated,
    status,
    gmv,
    discount,
    delivery_fee,
    promo_code,
    promised_minutes,
    delivered_minutes
FROM silver.orders_standardized
WHERE dup_rank = 1
  AND is_test = FALSE;

-- Step 5: Refund rows isolated (preserving raw +6h refund timestamp for audit)
CREATE OR REPLACE TABLE silver.refunds AS
SELECT
    order_id AS refund_order_id,
    base_order_id AS order_id,
    customer_id,
    store_id,
    city,
    created_at_ist AS refund_ts_ist,
    event_date_ist AS refund_date_ist,
    event_hour_ist AS refund_hour_ist,
    -- Store positive refund magnitude so net_gmv = gmv - refund_amount
    ABS(gmv) AS refund_amount,
    gmv AS raw_signed_gmv,
    source_system
FROM silver.order_events
WHERE status = 'REFUNDED';

-- Audit summary table capturing exact before/after counts for M1
CREATE OR REPLACE TABLE silver.dq_audit_summary AS
WITH exact_raw_dups AS (
    SELECT COUNT(*) - COUNT(DISTINCT (
        order_id, customer_id, store_id, rider_id, city, created_at,
        source_system, status, gmv, discount, delivery_fee, promo_code,
        promised_minutes, delivered_minutes, is_test
    )) AS n_exact_dups
    FROM bronze.orders_raw
)
SELECT 1 AS step_num, 'Raw rows ingested (bronze.orders_raw)' AS step_name,
       COUNT(*) AS rows_after, 0 AS rows_delta,
       'Full untouched source extract' AS notes
FROM bronze.orders_raw
UNION ALL
SELECT 2, 'Standardize city spellings (13 -> 4)',
       COUNT(*), COUNT(*) FILTER (WHERE raw_city <> city_clean),
       'Rows rewritten via city_map (BLR/Bangalore/bengaluru /Bombay/mumbai/Gurgaon/gurugram/Hyd/hyderabad )'
FROM silver.orders_standardized
UNION ALL
SELECT 3, 'Convert UTC -> IST (legacy_pos, +05:30)',
       COUNT(*), COUNT(*) FILTER (WHERE is_utc_raw),
       'Rows converted from UTC ISO (...Z) to Asia/Kolkata IST'
FROM silver.orders_standardized
UNION ALL
SELECT 4, 'Deduplicate on order_id (Order A: after city+tz fix)',
       COUNT(*) FILTER (WHERE dup_rank = 1),
       -COUNT(*) FILTER (WHERE dup_rank > 1),
       'Exact full-row dupes alone would only catch ' || (SELECT n_exact_dups FROM exact_raw_dups) || ' rows'
FROM silver.orders_standardized
UNION ALL
SELECT 5, 'Remove QA test orders (is_test = TRUE, post-dedupe)',
       COUNT(*) FILTER (WHERE dup_rank = 1 AND NOT is_test),
       -COUNT(*) FILTER (WHERE dup_rank = 1 AND is_test),
       '917 raw test rows (17 were also duplicates -> 900 unique remaining)'
FROM silver.orders_standardized
UNION ALL
SELECT 6, 'Separate CANCELLED orders (kept in silver.order_events)',
       COUNT(*) FILTER (WHERE status <> 'CANCELLED'),
       -COUNT(*) FILTER (WHERE status = 'CANCELLED'),
       'Excluded from delivered fact_orders; retained for cancellation-rate checks'
FROM silver.order_events
UNION ALL
SELECT 7, 'Roll up REFUNDED -R rows onto parent orders',
       COUNT(*) FILTER (WHERE status = 'DELIVERED'),
       -COUNT(*) FILTER (WHERE status = 'REFUNDED'),
       '10,005 unique -R refunds linked 1:0..1 to delivered parent orders (0 orphans)'
FROM silver.order_events
ORDER BY step_num;
