-- =============================================================================
-- 04_qa_checks.sql
-- Automated Data Quality & Referential Integrity Assertions
-- Every check returns (check_name, expected, actual, status) where status='PASS'
-- =============================================================================

SELECT * FROM (
    -- 1. Zero unmapped cities in Silver
    SELECT 'unmapped_cities_silver' AS check_name,
           0::DOUBLE AS expected,
           COUNT(*)::DOUBLE AS actual,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END AS status
    FROM silver.orders_standardized
    WHERE city_clean IS NULL

    UNION ALL
    -- 2. Zero null converted IST timestamps
    SELECT 'null_created_at_ist', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM silver.orders_standardized
    WHERE created_at_ist IS NULL

    UNION ALL
    -- 3. Zero duplicate order_ids in fact_orders
    SELECT 'duplicate_order_id_fact', 0,
           (COUNT(*) - COUNT(DISTINCT order_id))::DOUBLE,
           CASE WHEN COUNT(*) = COUNT(DISTINCT order_id) THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders

    UNION ALL
    -- 4. Full row reconciliation (raw = dupes + test_unique + cancelled + refunds + delivered)
    SELECT 'row_reconciliation_exact',
           (SELECT COUNT(*)::DOUBLE FROM bronze.orders_raw),
           (
               (SELECT COUNT(*) FROM silver.orders_standardized WHERE dup_rank > 1)
             + (SELECT COUNT(*) FROM silver.orders_standardized WHERE dup_rank = 1 AND is_test = TRUE)
             + (SELECT COUNT(*) FROM silver.order_events WHERE status = 'CANCELLED')
             + (SELECT COUNT(*) FROM silver.order_events WHERE status = 'REFUNDED')
             + (SELECT COUNT(*) FROM gold.fact_orders)
           )::DOUBLE,
           CASE WHEN (SELECT COUNT(*) FROM bronze.orders_raw) = (
               (SELECT COUNT(*) FROM silver.orders_standardized WHERE dup_rank > 1)
             + (SELECT COUNT(*) FROM silver.orders_standardized WHERE dup_rank = 1 AND is_test = TRUE)
             + (SELECT COUNT(*) FROM silver.order_events WHERE status = 'CANCELLED')
             + (SELECT COUNT(*) FROM silver.order_events WHERE status = 'REFUNDED')
             + (SELECT COUNT(*) FROM gold.fact_orders)
           ) THEN 'PASS' ELSE 'FAIL' END

    UNION ALL
    -- 5. Zero orphan FKs in fact_orders
    SELECT 'orphan_customer_fk', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders f
    LEFT JOIN gold.dim_customers c ON f.customer_id = c.customer_id
    WHERE c.customer_id IS NULL

    UNION ALL
    SELECT 'orphan_store_fk', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders f
    LEFT JOIN gold.dim_stores s ON f.store_id = s.store_id
    WHERE s.store_id IS NULL

    UNION ALL
    SELECT 'orphan_rider_fk', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders f
    LEFT JOIN gold.dim_riders r ON f.rider_id = r.rider_id
    WHERE r.rider_id IS NULL

    UNION ALL
    SELECT 'orphan_date_fk', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders f
    LEFT JOIN gold.dim_date d ON f.order_date_ist = d.date_ist
    WHERE d.date_ist IS NULL

    UNION ALL
    SELECT 'orphan_hour_fk', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders f
    LEFT JOIN gold.dim_hour_cost h ON f.hour_ist = h.hour_ist
    WHERE h.hour_ist IS NULL

    UNION ALL
    -- 6. Zero city mismatches across stores, customers, riders
    SELECT 'cross_dim_city_mismatch', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders f
    JOIN gold.dim_stores s    ON f.store_id = s.store_id
    JOIN gold.dim_customers c ON f.customer_id = c.customer_id
    JOIN gold.dim_riders r    ON f.rider_id = r.rider_id
    WHERE s.city <> c.city OR s.city <> r.city

    UNION ALL
    -- 7. Store-night spine exact count (16 night-enabled stores x 56 post-launch nights)
    SELECT 'store_nights_spine_count', 896,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 896 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_store_nights

    UNION ALL
    -- 8. Total fixed night store cost = 896 * 2300 = 2,060,800
    SELECT 'store_nights_fixed_cost_total', 2060800,
           SUM(fixed_night_cost)::DOUBLE,
           CASE WHEN ABS(SUM(fixed_night_cost) - 2060800) < 0.01 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_store_nights

    UNION ALL
    -- 9. Allocated store cost in semantic view == total fixed cost in fact_store_nights
    SELECT 'allocated_cost_reconciles_to_fixed',
           (SELECT SUM(fixed_night_cost) FROM gold.fact_store_nights),
           (SELECT SUM(allocated_night_store_cost) FROM gold.vw_orders_analytics WHERE is_night AND is_post_launch),
           CASE WHEN ABS(
               (SELECT SUM(fixed_night_cost) FROM gold.fact_store_nights)
             - (SELECT SUM(allocated_night_store_cost) FROM gold.vw_orders_analytics WHERE is_night AND is_post_launch)
           ) < 0.01 THEN 'PASS' ELSE 'FAIL' END

    UNION ALL
    -- 10. All unique refunds linked to delivered parent orders (0 orphans, exact sum)
    SELECT 'orphan_refunds_unmatched', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM silver.refunds r
    LEFT JOIN gold.fact_orders f ON r.order_id = f.order_id
    WHERE f.order_id IS NULL

    UNION ALL
    SELECT 'refund_sum_reconciles',
           (SELECT SUM(refund_amount) FROM silver.refunds),
           (SELECT SUM(refund_amount) FROM gold.fact_orders),
           CASE WHEN ABS((SELECT SUM(refund_amount) FROM silver.refunds) - (SELECT SUM(refund_amount) FROM gold.fact_orders)) < 0.01
                THEN 'PASS' ELSE 'FAIL' END

    UNION ALL
    -- 11. Domain invariants on fact_orders
    SELECT 'invalid_numeric_domain', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.fact_orders
    WHERE gmv <= 0
       OR discount < 0
       OR discount > gmv
       OR delivery_fee < 0
       OR refund_amount < 0
       OR refund_amount > gmv + 0.01
       OR promised_minutes <= 0
       OR delivered_minutes <= 0

    UNION ALL
    -- 12. No night orders fulfilled by non-night-enabled stores
    SELECT 'night_orders_non_night_store', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.vw_orders_analytics
    WHERE is_night = TRUE AND night_enabled = FALSE

    UNION ALL
    -- 13. Promo window discipline (NIGHT15 night-only, SAVE15 day-only)
    SELECT 'promo_window_violation', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM gold.vw_orders_analytics
    WHERE (promo_code = 'NIGHT15' AND is_night = FALSE)
       OR (promo_code = 'SAVE15' AND is_night = TRUE)

    UNION ALL
    -- 14. 1:1 customer <-> experiment assignment
    SELECT 'customer_experiment_cardinality_mismatch',
           (SELECT COUNT(*)::DOUBLE FROM bronze.customers_raw),
           (SELECT COUNT(*)::DOUBLE FROM gold.dim_customers),
           CASE WHEN (SELECT COUNT(*) FROM bronze.customers_raw) = (SELECT COUNT(*) FROM gold.dim_customers)
                AND (SELECT COUNT(*) FROM bronze.experiment_assignment_raw) = (SELECT COUNT(*) FROM gold.dim_customers)
                THEN 'PASS' ELSE 'FAIL' END

    UNION ALL
    -- 15. Confirm no duplicate order_id differs on ANY attribute after city+tz fix
    SELECT 'dup_conflict_after_normalization', 0,
           COUNT(*)::DOUBLE,
           CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM (
        SELECT order_id
        FROM silver.orders_standardized
        GROUP BY order_id
        HAVING COUNT(*) > 1
           AND (
               COUNT(DISTINCT customer_id) > 1 OR
               COUNT(DISTINCT store_id) > 1 OR
               COUNT(DISTINCT rider_id) > 1 OR
               COUNT(DISTINCT city_clean) > 1 OR
               COUNT(DISTINCT created_at_ist) > 1 OR
               COUNT(DISTINCT status) > 1 OR
               COUNT(DISTINCT gmv) > 1 OR
               COUNT(DISTINCT discount) > 1 OR
               COUNT(DISTINCT delivery_fee) > 1 OR
               COUNT(DISTINCT COALESCE(promo_code, 'NONE')) > 1 OR
               COUNT(DISTINCT promised_minutes) > 1 OR
               COUNT(DISTINCT COALESCE(delivered_minutes, -1)) > 1 OR
               COUNT(DISTINCT is_test) > 1
           )
    )
);
