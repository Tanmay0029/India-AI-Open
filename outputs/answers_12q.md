# Zippto Night Owl — Answers to the 12 Business Questions (M3)

All queries execute against the cleaned **DuckDB Star Schema** (`gold.fact_orders`, `gold.fact_store_nights`, `gold.dim_*`, `gold.vw_orders_analytics`, and `silver.*` / `bronze.*` for cleaning audit questions Q10–Q11).
Every result is independently cross-checked against pure Pandas in `tests/test_pipeline.py` (max numeric difference `< 0.01`).

| # | Question | Answer |
|---|---|---|
| **Q1** | How many delivered orders are there after cleaning (all 16 weeks)? | **316,981** delivered orders |
| **Q2** | Net GMV (GMV minus refunds) by city since launch, ranked. | #1 Bengaluru: ₹32,123,771.74; #2 Mumbai: ₹29,164,027.49; #3 Gurugram: ₹17,017,372.66; #4 Hyderabad: ₹16,815,852.52 |
| **Q3** | Share of orders since launch that are night orders (%). | **16.89%** (29,343 of 173,726) |
| **Q4** | Average order value (GMV) of night orders and of day orders since launch. | Night: **₹475.08** | Day: **₹575.30** |
| **Q5** | On-time % (delivered within promised minutes) for night and day orders since launch. | Night: **80.31%** | Day: **66.58%** |
| **Q6** | Contribution margin per order for night and day orders since launch | Night: **−₹21.52/order** | Day: **₹97.17/order** |
| **Q7** | Which city has the most negative contribution margin per night order? | **Hyderabad** (**−₹52.14/night order**, total −₹263,896.17) |
| **Q8** | Night repeat rate: of customers with >= 1 night order since launch, % placing >= 2. | **85.72%** (7,687 of 8,968 night customers) |
| **Q9** | Refund rate (refunded GMV as % of GMV) for night and day orders since launch. | Night: **2.72%** | Day: **1.81%** |
| **Q10** | How many duplicate order rows did you remove? (Full transparency breakdown) | **3,702** duplicate `order_id` rows removed (1,133 exact-raw + 2,569 cross-system/casing; 3,685 excluding 17 test dupes) |
| **Q11** | How many raw rows have timestamps stamped in UTC? | **102,224** raw rows (30.04% of 340,249, all `source_system='legacy_pos'`) |
| **Q12** | Experiment (ITT): night orders per assigned user in free_delivery vs control, and % lift. | Free delivery: **0.7467** | Control: **0.6501** | Lift: **+14.85%** |

---

## Exact SQL Queries & Output Tables

### Q1: How many delivered orders are there after cleaning (all 16 weeks)?
**Answer:** **316,981** delivered orders

```sql
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks
FROM gold.fact_orders
```

| delivered_orders_all_16_weeks |
| --- |
| 316981 |

### Q2: Net GMV (GMV minus refunds) by city since launch, ranked.
**Answer:** #1 Bengaluru: ₹32,123,771.74; #2 Mumbai: ₹29,164,027.49; #3 Gurugram: ₹17,017,372.66; #4 Hyderabad: ₹16,815,852.52

```sql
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
ORDER BY city_rank
```

| city | orders | gross_gmv | refunded_gmv | net_gmv | city_rank |
| --- | --- | --- | --- | --- | --- |
| Bengaluru | 58749 | 32768928.7 | 645156.96 | 32123771.74 | 1 |
| Mumbai | 53326 | 29750190.0 | 586162.51 | 29164027.49 | 2 |
| Gurugram | 31009 | 17351666.92 | 334294.26 | 17017372.66 | 3 |
| Hyderabad | 30642 | 17133019.82 | 317167.3 | 16815852.52 | 4 |

### Q3: Share of orders since launch that are night orders (%).
**Answer:** **16.89%** (29,343 of 173,726)

```sql
SELECT
    COUNT(*) AS total_orders_since_launch,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) FILTER (WHERE NOT is_night) AS day_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 4) AS night_order_share_pct
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
```

| total_orders_since_launch | night_orders | day_orders | night_order_share_pct |
| --- | --- | --- | --- |
| 173726.0 | 29343.0 | 144383.0 | 16.8904 |

### Q4: Average order value (GMV) of night orders and of day orders since launch.
**Answer:** Night: **₹475.08** | Day: **₹575.30**

```sql
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (Other Hours)' END AS period,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS total_gmv,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv_ref
FROM gold.vw_orders_analytics
WHERE is_post_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC
```

| period | orders | total_gmv | aov_gmv | aov_net_gmv_ref |
| --- | --- | --- | --- | --- |
| Night (00:00-04:00 IST) | 29343 | 13940154.26 | 475.08 | 462.16 |
| Day (Other Hours) | 144383 | 83063651.18 | 575.3 | 564.89 |

### Q5: On-time % (delivered within promised minutes) for night and day orders since launch.
**Answer:** Night: **80.31%** | Day: **66.58%**

```sql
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
ORDER BY is_night DESC
```

| period | orders | on_time_orders | on_time_pct | avg_delivered_min | avg_promised_min |
| --- | --- | --- | --- | --- | --- |
| Night (00:00-04:00 IST) | 29343 | 23566 | 80.31 | 12.51 | 15.0 |
| Day (Other Hours) | 144383 | 96136 | 66.58 | 9.12 | 10.0 |

### Q6: Contribution margin per order for night and day orders since launch
**Answer:** Night: **−₹21.52/order** | Day: **₹97.17/order**

```sql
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
ORDER BY o.is_night DESC
```

| period | orders | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | night_store_cost_per_order | contribution_margin_per_order | total_contribution_margin |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Night (00:00-04:00 IST) | 29343 | 113.71 | 58.0 | 7.0 | 70.23 | -21.52 | -631513.43 |
| Day (Other Hours) | 144383 | 138.99 | 34.81 | 7.0 | 0.0 | 97.17 | 14030313.76 |

### Q7: Which city has the most negative contribution margin per night order?
**Answer:** **Hyderabad** (**−₹52.14/night order**, total −₹263,896.17)

```sql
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
ORDER BY cm_per_night_order ASC
```

| city | night_orders | store_nights | zero_order_store_nights | net_rev_per_order | store_cost_per_order | cm_per_night_order | total_night_cm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Hyderabad | 5061 | 224 | 0 | 114.65 | 101.8 | -52.14 | -263896.17 |
| Gurugram | 5239 | 224 | 0 | 112.68 | 98.34 | -50.65 | -265379.95 |
| Mumbai | 8973 | 224 | 0 | 113.01 | 57.42 | -9.41 | -84421.58 |
| Bengaluru | 10070 | 224 | 0 | 114.39 | 51.16 | -1.77 | -17815.72 |

### Q8: Night repeat rate: of customers with >= 1 night order since launch, % placing >= 2.
**Answer:** **85.72%** (7,687 of 8,968 night customers)

```sql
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
FROM cust_night
```

| night_customers | repeat_night_customers | night_repeat_rate_pct | avg_night_orders_per_buyer |
| --- | --- | --- | --- |
| 8968.0 | 7687.0 | 85.72 | 3.272 |

### Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
**Answer:** Night: **2.72%** | Day: **1.81%**

```sql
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
ORDER BY is_night DESC
```

| period | orders | refunded_orders | gross_gmv | refunded_gmv | refund_rate_gmv_pct | refund_rate_orders_pct |
| --- | --- | --- | --- | --- | --- | --- |
| Night (00:00-04:00 IST) | 29343 | 1357 | 13940154.26 | 378998.28 | 2.72 | 4.62 |
| Day (Other Hours) | 144383 | 4320 | 83063651.18 | 1503782.75 | 1.81 | 2.99 |

### Q10: How many duplicate order rows did you remove? (Full transparency breakdown)
**Answer:** **3,702** duplicate `order_id` rows removed (1,133 exact-raw + 2,569 cross-system/casing; 3,685 excluding 17 test dupes)

```sql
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
CROSS JOIN exact_raw_dups e
```

| total_dup_order_id_rows_order_a | non_test_dup_rows_order_b | test_dup_rows | exact_full_row_dups | cross_system_or_city_casing_dups |
| --- | --- | --- | --- | --- |
| 3702 | 3685 | 17 | 1133 | 2569 |

### Q11: How many raw rows have timestamps stamped in UTC?
**Answer:** **102,224** raw rows (30.04% of 340,249, all `source_system='legacy_pos'`)

```sql
SELECT
    COUNT(*) AS raw_rows_total,
    COUNT(*) FILTER (WHERE is_utc_raw) AS raw_rows_in_utc,
    COUNT(*) FILTER (WHERE NOT is_utc_raw) AS raw_rows_in_ist,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_utc_raw) / COUNT(*), 2) AS utc_share_pct
FROM silver.orders_standardized
```

| raw_rows_total | raw_rows_in_utc | raw_rows_in_ist | utc_share_pct |
| --- | --- | --- | --- |
| 340249.0 | 102224.0 | 238025.0 | 30.04 |

### Q12: Experiment (ITT): night orders per assigned user in free_delivery vs control, and % lift.
**Answer:** Free delivery: **0.7467** | Control: **0.6501** | Lift: **+14.85%**

```sql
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
ORDER BY g.experiment_group DESC
```

| experiment_group | assigned_users | total_night_orders | night_orders_per_assigned_user | lift_pct_free_vs_control |
| --- | --- | --- | --- | --- |
| free_delivery | 21098 | 15754.0 | 0.746706 | 14.85 |
| control | 20902 | 13589.0 | 0.650129 | 14.85 |
