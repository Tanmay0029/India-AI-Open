-- =============================================================================
-- 08_bonus_analysis.sql
-- Bonus 1: Daytime Spillover / Cannibalization (Pre vs Post, Observational + Causal)
-- Bonus 2: Daily Night Demand Series (City & Total, 56 Post-Launch Nights)
-- =============================================================================

-- Bonus 1A: Observational Comparison (flagged for selection bias!)
WITH night_users AS (
    SELECT DISTINCT customer_id
    FROM gold.vw_orders_analytics
    WHERE is_post_launch = TRUE AND is_night = TRUE
)
SELECT
    CASE WHEN nu.customer_id IS NOT NULL THEN 'Ordered at Night (W9-W16)' ELSE 'Never Ordered at Night' END AS cohort,
    COUNT(*) AS users,
    ROUND(AVG(p.pre_orders), 3) AS pre_day_orders_per_user,
    ROUND(AVG(p.post_day_orders), 3) AS post_day_orders_per_user,
    ROUND(AVG(p.post_day_orders - p.pre_orders), 3) AS day_order_change
FROM gold.vw_experiment_user_panel p
LEFT JOIN night_users nu ON p.customer_id = nu.customer_id
GROUP BY 1;

-- Bonus 1B: Causal Diff-in-Diff (Random Assignment: free_delivery vs control on DAY orders!)
SELECT
    experiment_group,
    COUNT(*) AS users,
    ROUND(AVG(pre_orders), 4) AS pre_day_orders_per_user,
    ROUND(AVG(post_day_orders), 4) AS post_day_orders_per_user,
    ROUND(AVG(post_day_orders - pre_orders), 4) AS delta_day_orders,
    ROUND(AVG(pre_gmv), 2) AS pre_day_gmv_per_user,
    ROUND(AVG(post_day_gmv), 2) AS post_day_gmv_per_user
FROM gold.vw_experiment_user_panel
GROUP BY 1
ORDER BY 1 DESC;

-- Bonus 2: Daily Night Order Series (City x Date, guaranteed zero-fill via fact_store_nights)
SELECT
    sn.date_ist,
    d.day_name,
    d.is_weekend,
    d.week_num,
    s.city,
    SUM(sn.night_orders)::INTEGER AS night_orders
FROM gold.fact_store_nights sn
JOIN gold.dim_stores s ON sn.store_id = s.store_id
JOIN gold.dim_date d   ON sn.date_ist = d.date_ist
GROUP BY 1, 2, 3, 4, 5
ORDER BY 1, 5;
