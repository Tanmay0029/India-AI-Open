-- =============================================================================
-- 07_experiment.sql
-- Free Night Delivery A/B Experiment (Customer-Level ITT & Balance Queries)
-- =============================================================================

-- 1. User-level panel table (pre-launch W1-W8 + post-launch W9-W16 night & day)
CREATE OR REPLACE VIEW gold.vw_experiment_user_panel AS
WITH agg AS (
    SELECT
        customer_id,
        -- Pre-launch (W1-W8, daytime only since night launched in W9)
        COUNT(*) FILTER (WHERE NOT is_post_launch) AS pre_orders,
        SUM(gmv) FILTER (WHERE NOT is_post_launch) AS pre_gmv,
        SUM(discount) FILTER (WHERE NOT is_post_launch) AS pre_discount,
        SUM(contribution_margin) FILTER (WHERE NOT is_post_launch) AS pre_cm,
        -- Post-launch NIGHT (primary experiment window)
        COUNT(*) FILTER (WHERE is_post_launch AND is_night) AS post_night_orders,
        SUM(gmv) FILTER (WHERE is_post_launch AND is_night) AS post_night_gmv,
        SUM(refund_amount) FILTER (WHERE is_post_launch AND is_night) AS post_night_refund,
        SUM(delivery_fee) FILTER (WHERE is_post_launch AND is_night) AS post_night_delivery_fee,
        SUM(discount) FILTER (WHERE is_post_launch AND is_night) AS post_night_discount,
        SUM(contribution_margin) FILTER (WHERE is_post_launch AND is_night) AS post_night_cm,
        COUNT(*) FILTER (WHERE is_post_launch AND is_night AND promo_code = 'NIGHT15') AS post_night_promo_orders,
        COUNT(*) FILTER (WHERE is_post_launch AND is_night AND is_on_time) AS post_night_ontime_orders,
        -- Post-launch DAY (spillover / cannibalization check)
        COUNT(*) FILTER (WHERE is_post_launch AND NOT is_night) AS post_day_orders,
        SUM(gmv) FILTER (WHERE is_post_launch AND NOT is_night) AS post_day_gmv,
        SUM(contribution_margin) FILTER (WHERE is_post_launch AND NOT is_night) AS post_day_cm,
        -- Post-launch TOTAL
        COUNT(*) FILTER (WHERE is_post_launch) AS post_total_orders,
        SUM(contribution_margin) FILTER (WHERE is_post_launch) AS post_total_cm
    FROM gold.vw_orders_analytics
    GROUP BY customer_id
)
SELECT
    c.customer_id,
    c.city,
    c.signup_date,
    c.experiment_group,
    COALESCE(a.pre_orders, 0) AS pre_orders,
    COALESCE(a.pre_gmv, 0.0) AS pre_gmv,
    COALESCE(a.pre_discount, 0.0) AS pre_discount,
    COALESCE(a.pre_cm, 0.0) AS pre_cm,
    COALESCE(a.post_night_orders, 0) AS post_night_orders,
    (COALESCE(a.post_night_orders, 0) >= 1)::INTEGER AS post_night_converted,
    (COALESCE(a.post_night_orders, 0) >= 2)::INTEGER AS post_night_repeat,
    COALESCE(a.post_night_gmv, 0.0) AS post_night_gmv,
    COALESCE(a.post_night_refund, 0.0) AS post_night_refund,
    COALESCE(a.post_night_delivery_fee, 0.0) AS post_night_delivery_fee,
    COALESCE(a.post_night_discount, 0.0) AS post_night_discount,
    COALESCE(a.post_night_cm, 0.0) AS post_night_cm,
    COALESCE(a.post_night_promo_orders, 0) AS post_night_promo_orders,
    COALESCE(a.post_night_ontime_orders, 0) AS post_night_ontime_orders,
    COALESCE(a.post_day_orders, 0) AS post_day_orders,
    COALESCE(a.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(a.post_day_cm, 0.0) AS post_day_cm,
    COALESCE(a.post_total_orders, 0) AS post_total_orders,
    COALESCE(a.post_total_cm, 0.0) AS post_total_cm
FROM gold.dim_customers c
LEFT JOIN agg a ON c.customer_id = a.customer_id;

-- 2. Weekly Novelty Effect Check (W9..W16 by experiment_group)
WITH users_by_grp AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM gold.dim_customers
    GROUP BY experiment_group
),
weekly_night AS (
    SELECT
        week_num,
        experiment_group,
        COUNT(*) AS night_orders,
        COUNT(DISTINCT customer_id) AS night_buyers,
        AVG(gmv) AS aov_gmv,
        SUM(contribution_margin) AS total_cm,
        AVG(contribution_margin) AS cm_per_order,
        AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) AS on_time_pct
    FROM gold.vw_orders_analytics
    WHERE is_post_launch = TRUE
      AND is_night = TRUE
    GROUP BY 1, 2
)
SELECT
    w.week_num,
    w.experiment_group,
    u.assigned_users,
    w.night_orders,
    w.night_buyers,
    w.night_orders * 1.0 / u.assigned_users AS night_orders_per_user,
    100.0 * w.night_buyers / u.assigned_users AS conversion_pct,
    ROUND(w.aov_gmv, 2) AS aov_gmv,
    ROUND(w.cm_per_order, 2) AS cm_per_order,
    ROUND(w.total_cm / u.assigned_users, 2) AS cm_per_assigned_user,
    ROUND(100.0 * w.on_time_pct, 2) AS on_time_pct
FROM weekly_night w
JOIN users_by_grp u ON w.experiment_group = u.experiment_group
ORDER BY w.week_num, w.experiment_group DESC;

-- 3. Cancellation Rate Check (from silver.order_events, checks hidden bias!)
SELECT
    CASE WHEN (o.event_hour_ist BETWEEN 0 AND 3) THEN 'Night' ELSE 'Day' END AS day_night,
    c.experiment_group,
    COUNT(*) FILTER (WHERE o.status IN ('DELIVERED', 'CANCELLED')) AS placed_orders,
    COUNT(*) FILTER (WHERE o.status = 'CANCELLED') AS cancelled_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE o.status = 'CANCELLED')
          / COUNT(*) FILTER (WHERE o.status IN ('DELIVERED', 'CANCELLED')), 2) AS cancellation_rate_pct
FROM silver.order_events o
JOIN gold.dim_customers c ON o.customer_id = c.customer_id
WHERE o.event_date_ist >= DATE '2026-09-28'
  AND o.event_date_ist <= DATE '2026-11-22'
GROUP BY 1, 2
ORDER BY 1 DESC, 2 DESC;
