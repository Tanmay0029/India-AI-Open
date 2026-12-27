-- =============================================================================
-- 06_unit_economics.sql
-- Full Contribution Margin Waterfall Slices (Post-Launch, W9..W16)
-- =============================================================================

-- 1. By Hour Band (including pre-launch comparison via period label)
SELECT
    CASE WHEN is_post_launch THEN 'Post-Launch (W9-W16)' ELSE 'Pre-Launch (W1-W8)' END AS period,
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
    ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
    ROUND(AVG(allocated_night_store_cost), 2) AS night_store_per_order,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(AVG(cm_refund_margin_adj), 2) AS cm_refund_margin_adj_per_order,
    ROUND(AVG(cm_refund_full_adj), 2) AS cm_refund_full_adj_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM gold.vw_orders_analytics
GROUP BY 1, 2
ORDER BY 1, 2;

-- 2. By City x Night/Day (Post-Launch)
SELECT
    city,
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS day_night,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
    ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
    ROUND(AVG(allocated_night_store_cost), 2) AS night_store_per_order,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY 1, 2
ORDER BY 2 DESC, cm_per_order ASC;

-- 3. By Individual Night-Enabled Store (for Drill-Down & Breakeven Check)
WITH store_orders AS (
    SELECT
        store_id,
        COUNT(*) AS night_orders,
        AVG(gmv) AS aov_gmv,
        AVG(net_revenue) AS net_rev_per_order,
        AVG(rider_cost + packaging_cost) AS var_cost_per_order,
        AVG(net_revenue - rider_cost - packaging_cost) AS cm_before_store_fixed
    FROM gold.vw_orders_analytics
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY store_id
),
store_fixed AS (
    SELECT
        sn.store_id,
        s.city,
        COUNT(*) AS store_nights,
        MIN(sn.night_orders) AS min_orders_night,
        MAX(sn.night_orders) AS max_orders_night,
        SUM(sn.fixed_night_cost) AS total_fixed_cost,
        AVG(sn.fixed_night_cost) AS fixed_per_night
    FROM gold.fact_store_nights sn
    JOIN gold.dim_stores s ON sn.store_id = s.store_id
    GROUP BY sn.store_id, s.city
)
SELECT
    sf.store_id,
    sf.city,
    so.night_orders,
    sf.store_nights,
    ROUND(so.night_orders * 1.0 / sf.store_nights, 1) AS avg_orders_per_night,
    sf.min_orders_night,
    sf.max_orders_night,
    ROUND(so.aov_gmv, 2) AS aov_gmv,
    ROUND(so.cm_before_store_fixed, 2) AS unit_cm_pre_fixed,
    ROUND(sf.total_fixed_cost / so.night_orders, 2) AS fixed_cost_per_order,
    ROUND(so.cm_before_store_fixed - sf.total_fixed_cost / so.night_orders, 2) AS cm_per_order,
    CASE
        WHEN so.cm_before_store_fixed > 0
            THEN ROUND(sf.fixed_per_night / so.cm_before_store_fixed, 1)
        ELSE NULL
    END AS breakeven_orders_per_night
FROM store_fixed sf
LEFT JOIN store_orders so ON sf.store_id = so.store_id
ORDER BY cm_per_order ASC;

-- 4. By Promo Code x Night/Day (Post-Launch)
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS day_night,
    promo_code,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY 1, 2
ORDER BY 1 DESC, orders DESC;

-- 5. Refund Timing Lag Audit (+6.0h lag impact on Day vs Night GMV & Refund Rate)
WITH parent_attr AS (
    SELECT
        o.is_night AS parent_is_night,
        o.is_post_launch AS parent_is_post_launch,
        COUNT(*) AS n_refunds,
        SUM(r.refund_amount) AS refund_gmv
    FROM silver.refunds r
    JOIN gold.vw_orders_analytics o ON r.order_id = o.order_id
    GROUP BY 1, 2
),
naive_attr AS (
    SELECT
        (r.refund_hour_ist BETWEEN 0 AND 3) AS naive_is_night,
        (r.refund_date_ist >= DATE '2026-09-28') AS naive_is_post_launch,
        COUNT(*) AS n_refunds,
        SUM(r.refund_amount) AS refund_gmv
    FROM silver.refunds r
    GROUP BY 1, 2
)
SELECT
    COALESCE(p.parent_is_post_launch, n.naive_is_post_launch) AS is_post_launch,
    COALESCE(p.parent_is_night, n.naive_is_night) AS is_night,
    COALESCE(p.n_refunds, 0) AS correct_parent_refund_cnt,
    ROUND(COALESCE(p.refund_gmv, 0), 2) AS correct_parent_refund_gmv,
    COALESCE(n.n_refunds, 0) AS naive_ts_refund_cnt,
    ROUND(COALESCE(n.refund_gmv, 0), 2) AS naive_ts_refund_gmv
FROM parent_attr p
FULL OUTER JOIN naive_attr n
    ON p.parent_is_post_launch = n.naive_is_post_launch
   AND p.parent_is_night = n.naive_is_night
ORDER BY 1, 2;
