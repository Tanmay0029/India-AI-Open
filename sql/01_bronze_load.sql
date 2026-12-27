-- =============================================================================
-- 01_bronze_load.sql
-- Layer: BRONZE (Immutable Raw Ingestion)
-- Senior DE Rationale:
--   - Raw CSV/JSON files are loaded untouched so every "before vs after" metric
--     in M1 stays 100% auditable and reproducible.
--   - created_at is explicitly ingested as VARCHAR (NOT auto-parsed TIMESTAMP)
--     because orders.csv mixes UTC ISO strings ('...Z') and naive IST strings.
--     Auto-parsing would silently distort timezones or coerce mixed formats.
--   - Rejected alternative: mutating CSVs or running UPDATE/DELETE directly on
--     bronze tables (destroys lineage and breaks before/after auditability).
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

CREATE OR REPLACE TABLE bronze.orders_raw AS
SELECT *
FROM read_csv(
    'dataset/orders.csv',
    header = true,
    types = {
        'order_id': 'VARCHAR',
        'customer_id': 'VARCHAR',
        'store_id': 'VARCHAR',
        'rider_id': 'VARCHAR',
        'city': 'VARCHAR',
        'created_at': 'VARCHAR',
        'source_system': 'VARCHAR',
        'status': 'VARCHAR',
        'gmv': 'DOUBLE',
        'discount': 'DOUBLE',
        'delivery_fee': 'DOUBLE',
        'promo_code': 'VARCHAR',
        'promised_minutes': 'INTEGER',
        'delivered_minutes': 'INTEGER',
        'is_test': 'BOOLEAN'
    }
);

CREATE OR REPLACE TABLE bronze.customers_raw AS
SELECT *
FROM read_csv(
    'dataset/customers.csv',
    header = true,
    types = {
        'customer_id': 'VARCHAR',
        'city': 'VARCHAR',
        'signup_date': 'DATE'
    }
);

CREATE OR REPLACE TABLE bronze.experiment_assignment_raw AS
SELECT *
FROM read_csv(
    'dataset/experiment_assignment.csv',
    header = true,
    types = {
        'customer_id': 'VARCHAR',
        'experiment_group': 'VARCHAR',
        'assigned_at': 'DATE'
    }
);

CREATE OR REPLACE TABLE bronze.stores_raw AS
SELECT *
FROM read_csv(
    'dataset/stores.csv',
    header = true,
    types = {
        'store_id': 'VARCHAR',
        'city': 'VARCHAR',
        'night_enabled': 'BOOLEAN'
    }
);

CREATE OR REPLACE TABLE bronze.riders_raw AS
SELECT *
FROM read_csv(
    'dataset/riders.csv',
    header = true,
    types = {
        'rider_id': 'VARCHAR',
        'city': 'VARCHAR'
    }
);

CREATE OR REPLACE TABLE bronze.cost_rider_by_hour_raw AS
SELECT *
FROM read_csv(
    'dataset/cost_rider_by_hour.csv',
    header = true,
    types = {
        'hour': 'INTEGER',
        'rider_cost_per_order': 'DOUBLE'
    }
);

CREATE OR REPLACE TABLE bronze.cost_sheet_raw AS
SELECT *
FROM read_json_auto('dataset/cost_sheet.json');
