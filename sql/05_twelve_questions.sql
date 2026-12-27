-- =============================================================================
-- 05_twelve_questions.sql
-- Standalone Auditable Queries for Zippto Night Owl Questions Q1..Q12
-- Each query is delimited by `-- [Q<n>]` so src/run_analytics.py extracts and
-- executes every exact query verbatim and publishes it in answers_12q.md.
-- =============================================================================

-- [Q1] How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks
FROM gold.fact_orders;

-- [Q2] Net GMV (GMV minus refunds) by city since launch, ranked.
SELECT
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY city
ORDER BY city_rank;

-- [Q3] Share of orders since launch that are night orders (%).
SELECT
    COUNT(*) AS total_orders_since_launch,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) FILTER (WHERE NOT is_night) AS day_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 4) AS night_order_share_pct
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE;

-- [Q4] Average order value (GMV) of night orders and of day orders since launch.
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (Other Hours)' END AS period,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS total_gmv,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv_ref
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;

-- [Q5] On-time % (delivered within promised minutes) for night and day orders since launch.
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (Other Hours)' END AS period,
    COUNT(*) AS orders,
    COUNT(*) FILTER (WHERE is_on_time) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;

-- [Q6] Contribution margin per order for night and day orders since launch
--      (includes ALL store-nights from gold.fact_store_nights, even 0-order nights!)
WITH order_agg AS (
    SELECT
        is_night,
        COUNT(*) AS orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost
    FROM gold.vw_orders_analytics
    WHERE is_post_launch = TRUE
    GROUP BY is_night
),
night_store_pool AS (
    SELECT SUM(fixed_night_cost) AS total_night_store_cost
    FROM gold.fact_store_nights
)
SELECT
    CASE WHEN o.is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (Other Hours)' END AS period,
    o.orders,
    ROUND(o.total_net_revenue / o.orders, 2) AS net_revenue_per_order,
    ROUND(o.total_rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.total_packaging_cost / o.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN o.is_night THEN sp.total_night_store_cost ELSE 0.0 END / o.orders, 2) AS night_store_cost_per_order,
    ROUND(
        (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost
         - CASE WHEN o.is_night THEN sp.total_night_store_cost ELSE 0.0 END) / o.orders,
        2
    ) AS contribution_margin_per_order,
    ROUND(
        o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost
        - CASE WHEN o.is_night THEN sp.total_night_store_cost ELSE 0.0 END,
        2
    ) AS total_contribution_margin
FROM order_agg o
CROSS JOIN night_store_pool sp
ORDER BY o.is_night DESC;

-- [Q7] Which city has the most negative contribution margin per night order?
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost
    FROM gold.vw_orders_analytics
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY city
),
city_store_nights AS (
    SELECT
        s.city,
        COUNT(*) AS store_nights,
        COUNT(*) FILTER (WHERE sn.night_orders = 0) AS zero_order_store_nights,
        SUM(sn.fixed_night_cost) AS total_night_store_cost
    FROM gold.fact_store_nights sn
    INNER JOIN gold.dim_stores s ON sn.store_id = s.store_id
    GROUP BY s.city
)
SELECT
    o.city,
    o.night_orders,
    sn.store_nights,
    sn.zero_order_store_nights,
    ROUND(o.total_net_revenue / o.night_orders, 2) AS net_rev_per_order,
    ROUND(sn.total_night_store_cost / o.night_orders, 2) AS store_cost_per_order,
    ROUND(
        (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - sn.total_night_store_cost)
        / o.night_orders,
        2
    ) AS cm_per_night_order,
    ROUND(
        o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - sn.total_night_store_cost,
        2
    ) AS total_night_cm
FROM city_orders o
INNER JOIN city_store_nights sn ON o.city = sn.city
ORDER BY cm_per_night_order ASC;

-- [Q8] Night repeat rate: of customers with >= 1 night order since launch, % placing >= 2.
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM gold.vw_orders_analytics
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_night_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct,
    ROUND(AVG(night_orders), 3) AS avg_night_orders_per_buyer
FROM cust_night;

-- [Q9] Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (Other Hours)' END AS period,
    COUNT(*) AS orders,
    COUNT(*) FILTER (WHERE is_refunded) AS refunded_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_gmv_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_refunded) / COUNT(*), 2) AS refund_rate_orders_pct
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;

-- [Q10] How many duplicate order rows did you remove? (Full transparency breakdown)
WITH exact_raw_dups AS (
    SELECT COUNT(*) - COUNT(DISTINCT (
        order_id, customer_id, store_id, rider_id, city, created_at,
        source_system, status, gmv, discount, delivery_fee, promo_code,
        promised_minutes, delivered_minutes, is_test
    )) AS exact_full_row_dups
    FROM bronze.orders_raw
),
dup_counts AS (
    SELECT
        COUNT(*) FILTER (WHERE dup_rank > 1) AS total_dup_order_id_rows_order_a,
        COUNT(*) FILTER (WHERE dup_rank > 1 AND NOT is_test) AS non_test_dup_rows_order_b,
        COUNT(*) FILTER (WHERE dup_rank > 1 AND is_test) AS test_dup_rows
    FROM silver.orders_standardized
)
SELECT
    d.total_dup_order_id_rows_order_a,
    d.non_test_dup_rows_order_b,
    d.test_dup_rows,
    e.exact_full_row_dups,
    (d.total_dup_order_id_rows_order_a - e.exact_full_row_dups) AS cross_system_or_city_casing_dups
FROM dup_counts d
CROSS JOIN exact_raw_dups e;

-- [Q11] How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS raw_rows_total,
    COUNT(*) FILTER (WHERE is_utc_raw) AS raw_rows_in_utc,
    COUNT(*) FILTER (WHERE NOT is_utc_raw) AS raw_rows_in_ist,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_utc_raw) / COUNT(*), 2) AS utc_share_pct
FROM silver.orders_standardized;

-- [Q12] Experiment (ITT): night orders per assigned user in free_delivery vs control, and % lift.
WITH user_night AS (
    SELECT
        c.customer_id,
        c.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM gold.dim_customers c
    LEFT JOIN gold.vw_orders_analytics o
        ON c.customer_id = o.customer_id
       AND o.is_post_launch = TRUE
       AND o.is_night = TRUE
    GROUP BY c.customer_id, c.experiment_group
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_user
    FROM user_night
    GROUP BY experiment_group
)
SELECT
    g.experiment_group,
    g.assigned_users,
    g.total_night_orders,
    ROUND(g.night_orders_per_user, 6) AS night_orders_per_assigned_user,
    ROUND(
        100.0 * (
            (SELECT night_orders_per_user FROM grp WHERE experiment_group = 'free_delivery')
          / (SELECT night_orders_per_user FROM grp WHERE experiment_group = 'control') - 1.0
        ),
        2
    ) AS lift_pct_free_vs_control
FROM grp g
ORDER BY g.experiment_group DESC;
