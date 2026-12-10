# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
payload = '''
-- ============================================================================
-- CREATE FACT TABLE: fact_sales_daily
-- ============================================================================

DROP TABLE IF EXISTS fact_sales_daily CASCADE;

CREATE TABLE fact_sales_daily (
    sale_id BIGSERIAL,
    sale_date DATE NOT NULL,
    sale_timestamp TIMESTAMP NOT NULL,

    -- Product dimensions
    product_id VARCHAR(50) NOT NULL,
    product_name VARCHAR(100) NOT NULL,
    product_sku VARCHAR(50),

    -- Category dimensions
    category_id VARCHAR(50) NOT NULL,
    category_name VARCHAR(100) NOT NULL,
    sub_category_id VARCHAR(50),
    sub_category_name VARCHAR(100),

    -- Customer dimensions
    customer_id VARCHAR(50) NOT NULL,
    customer_name VARCHAR(100) NOT NULL,
    customer_type VARCHAR(50),  -- 'Retail', 'Wholesale', 'Online'
    customer_segment VARCHAR(50),  -- 'Premium', 'Standard', 'Budget'

    -- Geographic dimensions
    region_id VARCHAR(50) NOT NULL,
    region_name VARCHAR(100) NOT NULL,
    sub_region_id VARCHAR(50),
    sub_region_name VARCHAR(100),
    country_id VARCHAR(50),
    country_name VARCHAR(100),
    state_id VARCHAR(50),
    state_name VARCHAR(100),
    city_id VARCHAR(50),
    city_name VARCHAR(100),

    -- Store dimensions
    store_id VARCHAR(50) NOT NULL,
    store_name VARCHAR(100) NOT NULL,
    store_type VARCHAR(50),  -- 'Flagship', 'Standard', 'Outlet'

    -- Channel dimensions
    sales_channel VARCHAR(50),  -- 'Online', 'In-Store', 'Phone', 'Mobile App'

    -- Measures
    revenue DECIMAL(15,2) NOT NULL,
    units_sold INTEGER NOT NULL,
    cost DECIMAL(15,2) NOT NULL,
    discount_amount DECIMAL(15,2) DEFAULT 0,
    shipping_cost DECIMAL(15,2) DEFAULT 0,
    tax_amount DECIMAL(15,2) DEFAULT 0,

    -- Calculated measures (can be computed)
    gross_profit DECIMAL(15,2) GENERATED ALWAYS AS (revenue - cost) STORED,
    net_revenue DECIMAL(15,2) GENERATED ALWAYS AS (revenue - discount_amount) STORED,
    profit_margin DECIMAL(6,2) GENERATED ALWAYS AS (
        CASE
            WHEN revenue > 0 THEN
                LEAST(((revenue - cost) / revenue * 100), 100.00)
            ELSE 0
        END
    ) STORED,

    -- Metadata
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (sale_id)
);

-- Create indexes for performance
CREATE INDEX idx_fact_sales_date ON fact_sales_daily(sale_date);
CREATE INDEX idx_fact_sales_product ON fact_sales_daily(product_id);
CREATE INDEX idx_fact_sales_category ON fact_sales_daily(category_id);
CREATE INDEX idx_fact_sales_customer ON fact_sales_daily(customer_id);
CREATE INDEX idx_fact_sales_region ON fact_sales_daily(region_id);
CREATE INDEX idx_fact_sales_store ON fact_sales_daily(store_id);
CREATE INDEX idx_fact_sales_channel ON fact_sales_daily(sales_channel);
CREATE INDEX idx_fact_sales_composite ON fact_sales_daily(sale_date, product_id, store_id);

-- ============================================================================
-- LOOKUP TABLES FOR REFERENCE DATA
-- ============================================================================

-- Products lookup
DROP TABLE IF EXISTS dim_products CASCADE;
CREATE TABLE dim_products (
    product_id VARCHAR(50) PRIMARY KEY,
    product_name VARCHAR(100) NOT NULL,
    product_sku VARCHAR(50),
    category_id VARCHAR(50),
    sub_category_id VARCHAR(50)
);

-- Categories lookup
DROP TABLE IF EXISTS dim_categories CASCADE;
CREATE TABLE dim_categories (
    category_id VARCHAR(50) PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL,
    sub_category_id VARCHAR(50),
    sub_category_name VARCHAR(100)
);

-- Regions lookup
DROP TABLE IF EXISTS dim_regions CASCADE;
CREATE TABLE dim_regions (
    region_id VARCHAR(50) PRIMARY KEY,
    region_name VARCHAR(100) NOT NULL,
    sub_region_id VARCHAR(50),
    sub_region_name VARCHAR(100),
    country_id VARCHAR(50),
    country_name VARCHAR(100),
    state_id VARCHAR(50),
    state_name VARCHAR(100)
);

-- Stores lookup
DROP TABLE IF EXISTS dim_stores CASCADE;
CREATE TABLE dim_stores (
    store_id VARCHAR(50) PRIMARY KEY,
    store_name VARCHAR(100) NOT NULL,
    store_type VARCHAR(50),
    region_id VARCHAR(50),
    city_id VARCHAR(50),
    city_name VARCHAR(100)
);

-- ============================================================================
-- STORED PROCEDURE: Generate Sample Data
-- Fixed version without COMMIT statements
-- ============================================================================

CREATE OR REPLACE PROCEDURE generate_sample_sales_data(
    p_num_rows INTEGER DEFAULT 10000000,
    p_start_date DATE DEFAULT '2023-01-01',
    p_end_date DATE DEFAULT CURRENT_DATE,
    p_batch_size INTEGER DEFAULT 100000
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_batch_count INTEGER;
    v_current_batch INTEGER := 0;
    v_rows_inserted INTEGER := 0;
    v_start_time TIMESTAMP;
    v_batch_start_time TIMESTAMP;
BEGIN
    v_start_time := clock_timestamp();
    v_batch_count := CEIL(p_num_rows::NUMERIC / p_batch_size);

    RAISE NOTICE 'Starting data generation...';
    RAISE NOTICE 'Target rows: %', p_num_rows;
    RAISE NOTICE 'Date range: % to %', p_start_date, p_end_date;
    RAISE NOTICE 'Batch size: %', p_batch_size;
    RAISE NOTICE 'Total batches: %', v_batch_count;
    RAISE NOTICE '----------------------------------------';

    -- Loop through batches
    FOR v_current_batch IN 1..v_batch_count LOOP
        v_batch_start_time := clock_timestamp();

        -- Insert batch
        INSERT INTO fact_sales_daily (
            sale_date,
            sale_timestamp,
            product_id,
            product_name,
            product_sku,
            category_id,
            category_name,
            sub_category_id,
            sub_category_name,
            customer_id,
            customer_name,
            customer_type,
            customer_segment,
            region_id,
            region_name,
            sub_region_id,
            sub_region_name,
            country_id,
            country_name,
            state_id,
            state_name,
            city_id,
            city_name,
            store_id,
            store_name,
            store_type,
            sales_channel,
            revenue,
            units_sold,
            cost,
            discount_amount,
            shipping_cost,
            tax_amount
        )
        SELECT
            -- Date (random within range)
            p_start_date + (RANDOM() * (p_end_date - p_start_date))::INTEGER AS sale_date,

            -- Timestamp (random time of day)
            (p_start_date + (RANDOM() * (p_end_date - p_start_date))::INTEGER)::TIMESTAMP
                + (RANDOM() * INTERVAL '24 hours') AS sale_timestamp,

            -- Product (100 products)
            'PROD_' || LPAD((RANDOM() * 99 + 1)::INTEGER::TEXT, 4, '0') AS product_id,
            CASE (RANDOM() * 99)::INTEGER % 10
                WHEN 0 THEN 'Laptop Pro 15'
                WHEN 1 THEN 'Wireless Mouse'
                WHEN 2 THEN 'USB-C Cable'
                WHEN 3 THEN 'Bluetooth Headphones'
                WHEN 4 THEN 'External SSD 1TB'
                WHEN 5 THEN 'Webcam HD'
                WHEN 6 THEN 'Mechanical Keyboard'
                WHEN 7 THEN 'Monitor 27 inch'
                WHEN 8 THEN 'Laptop Stand'
                ELSE 'Office Chair'
            END AS product_name,
            'SKU-' || LPAD((RANDOM() * 9999)::INTEGER::TEXT, 6, '0') AS product_sku,

            -- Category (10 categories)
            'CAT_' || LPAD((RANDOM() * 9 + 1)::INTEGER::TEXT, 2, '0') AS category_id,
            CASE (RANDOM() * 9)::INTEGER
                WHEN 0 THEN 'Electronics'
                WHEN 1 THEN 'Computers'
                WHEN 2 THEN 'Accessories'
                WHEN 3 THEN 'Furniture'
                WHEN 4 THEN 'Office Supplies'
                WHEN 5 THEN 'Peripherals'
                WHEN 6 THEN 'Storage'
                WHEN 7 THEN 'Audio'
                WHEN 8 THEN 'Video'
                ELSE 'Networking'
            END AS category_name,
            'SUBCAT_' || LPAD((RANDOM() * 29 + 1)::INTEGER::TEXT, 3, '0') AS sub_category_id,
            CASE (RANDOM() * 9)::INTEGER
                WHEN 0 THEN 'Premium Electronics'
                WHEN 1 THEN 'Gaming Computers'
                WHEN 2 THEN 'Wireless Accessories'
                WHEN 3 THEN 'Ergonomic Furniture'
                WHEN 4 THEN 'Paper Products'
                WHEN 5 THEN 'Input Devices'
                WHEN 6 THEN 'External Storage'
                WHEN 7 THEN 'Professional Audio'
                WHEN 8 THEN 'Streaming Video'
                ELSE 'Enterprise Network'
            END AS sub_category_name,

            -- Customer (1000 customers)
            'CUST_' || LPAD((RANDOM() * 999 + 1)::INTEGER::TEXT, 6, '0') AS customer_id,
            'Customer ' || LPAD((RANDOM() * 999 + 1)::INTEGER::TEXT, 6, '0') AS customer_name,
            CASE (RANDOM() * 2)::INTEGER
                WHEN 0 THEN 'Retail'
                WHEN 1 THEN 'Wholesale'
                ELSE 'Online'
            END AS customer_type,
            CASE (RANDOM() * 2)::INTEGER
                WHEN 0 THEN 'Premium'
                WHEN 1 THEN 'Standard'
                ELSE 'Budget'
            END AS customer_segment,

            -- Region (20 regions)
            'REG_' || LPAD((RANDOM() * 19 + 1)::INTEGER::TEXT, 2, '0') AS region_id,
            CASE (RANDOM() * 19)::INTEGER % 5
                WHEN 0 THEN 'North America'
                WHEN 1 THEN 'Europe'
                WHEN 2 THEN 'Asia Pacific'
                WHEN 3 THEN 'Latin America'
                ELSE 'Middle East Africa'
            END AS region_name,
            'SUBREG_' || LPAD((RANDOM() * 49 + 1)::INTEGER::TEXT, 3, '0') AS sub_region_id,
            CASE (RANDOM() * 9)::INTEGER
                WHEN 0 THEN 'Northeast USA'
                WHEN 1 THEN 'Western Europe'
                WHEN 2 THEN 'Southeast Asia'
                WHEN 3 THEN 'South America'
                WHEN 4 THEN 'Gulf States'
                WHEN 5 THEN 'Pacific Northwest'
                WHEN 6 THEN 'Eastern Europe'
                WHEN 7 THEN 'East Asia'
                WHEN 8 THEN 'Central America'
                ELSE 'North Africa'
            END AS sub_region_name,
            'COUNTRY_' || LPAD((RANDOM() * 49 + 1)::INTEGER::TEXT, 3, '0') AS country_id,
            CASE (RANDOM() * 9)::INTEGER
                WHEN 0 THEN 'United States'
                WHEN 1 THEN 'United Kingdom'
                WHEN 2 THEN 'Germany'
                WHEN 3 THEN 'France'
                WHEN 4 THEN 'Japan'
                WHEN 5 THEN 'China'
                WHEN 6 THEN 'Brazil'
                WHEN 7 THEN 'India'
                WHEN 8 THEN 'Australia'
                ELSE 'Canada'
            END AS country_name,
            'STATE_' || LPAD((RANDOM() * 99 + 1)::INTEGER::TEXT, 3, '0') AS state_id,
            CASE (RANDOM() * 9)::INTEGER
                WHEN 0 THEN 'California'
                WHEN 1 THEN 'New York'
                WHEN 2 THEN 'Texas'
                WHEN 3 THEN 'Florida'
                WHEN 4 THEN 'Illinois'
                WHEN 5 THEN 'Pennsylvania'
                WHEN 6 THEN 'Ohio'
                WHEN 7 THEN 'Georgia'
                WHEN 8 THEN 'Washington'
                ELSE 'Massachusetts'
            END AS state_name,
            'CITY_' || LPAD((RANDOM() * 499 + 1)::INTEGER::TEXT, 4, '0') AS city_id,
            CASE (RANDOM() * 9)::INTEGER
                WHEN 0 THEN 'New York'
                WHEN 1 THEN 'Los Angeles'
                WHEN 2 THEN 'Chicago'
                WHEN 3 THEN 'Houston'
                WHEN 4 THEN 'Phoenix'
                WHEN 5 THEN 'Philadelphia'
                WHEN 6 THEN 'San Antonio'
                WHEN 7 THEN 'San Diego'
                WHEN 8 THEN 'Dallas'
                ELSE 'San Francisco'
            END AS city_name,

            -- Store (500 stores)
            'STORE_' || LPAD((RANDOM() * 499 + 1)::INTEGER::TEXT, 5, '0') AS store_id,
            'Store ' || LPAD((RANDOM() * 499 + 1)::INTEGER::TEXT, 5, '0') AS store_name,
            CASE (RANDOM() * 2)::INTEGER
                WHEN 0 THEN 'Flagship'
                WHEN 1 THEN 'Standard'
                ELSE 'Outlet'
            END AS store_type,

            -- Channel
            CASE (RANDOM() * 3)::INTEGER
                WHEN 0 THEN 'Online'
                WHEN 1 THEN 'In-Store'
                WHEN 2 THEN 'Phone'
                ELSE 'Mobile App'
            END AS sales_channel,

            -- Measures (realistic ranges)
            (RANDOM() * 9900 + 100)::DECIMAL(15,2) AS revenue,  -- $100 to $10,000
            (RANDOM() * 9 + 1)::INTEGER AS units_sold,  -- 1 to 10 units
            (RANDOM() * 4900 + 50)::DECIMAL(15,2) AS cost,  -- $50 to $5,000
            (RANDOM() * 990 + 10)::DECIMAL(15,2) AS discount_amount,  -- $10 to $1,000
            (RANDOM() * 90 + 10)::DECIMAL(15,2) AS shipping_cost,  -- $10 to $100
            (RANDOM() * 490 + 10)::DECIMAL(15,2) AS tax_amount  -- $10 to $500
        FROM generate_series(1, LEAST(p_batch_size, p_num_rows - v_rows_inserted));

        v_rows_inserted := v_rows_inserted + p_batch_size;

        -- Progress report
        RAISE NOTICE 'Batch % of % complete (% rows) - Time: %',
            v_current_batch,
            v_batch_count,
            v_rows_inserted,
            clock_timestamp() - v_batch_start_time;

        -- Exit if we've inserted enough rows
        EXIT WHEN v_rows_inserted >= p_num_rows;
    END LOOP;

    -- Create statistics for better query performance
    ANALYZE fact_sales_daily;

    RAISE NOTICE '----------------------------------------';
    RAISE NOTICE 'Data generation complete!';
    RAISE NOTICE 'Total rows inserted: %', v_rows_inserted;
    RAISE NOTICE 'Total time: %', clock_timestamp() - v_start_time;
    RAISE NOTICE 'Average rate: % rows/second',
        ROUND(v_rows_inserted / EXTRACT(EPOCH FROM (clock_timestamp() - v_start_time)));

END;
$$;

-- ============================================================================
-- USAGE EXAMPLES
-- ============================================================================

-- Example 1: Generate 10 million rows (default)
-- CALL generate_sample_sales_data();

-- Example 2: Generate 1 million rows for testing
 CALL generate_sample_sales_data(p_num_rows := 100000);

-- Example 3: Generate 10 million rows for specific date range
-- CALL generate_sample_sales_data(
--     p_num_rows := 10000000,
--     p_start_date := '2023-01-01',
--     p_end_date := '2024-12-31'
-- );

-- Example 4: Generate with larger batch size for faster insertion
-- CALL generate_sample_sales_data(
--     p_num_rows := 10000000,
--     p_batch_size := 250000
-- );

-- ============================================================================
-- VERIFICATION QUERIES
-- ============================================================================

-- Check total rows
-- SELECT COUNT(*) AS total_rows FROM fact_sales_daily;

-- Check date range
-- SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date FROM fact_sales_daily;

-- Check data distribution by dimension
-- SELECT
--     COUNT(DISTINCT product_id) AS products,
--     COUNT(DISTINCT category_id) AS categories,
--     COUNT(DISTINCT customer_id) AS customers,
--     COUNT(DISTINCT region_id) AS regions,
--     COUNT(DISTINCT store_id) AS stores
-- FROM fact_sales_daily;

-- Sample data preview
-- SELECT * FROM fact_sales_daily LIMIT 10;

-- Check revenue statistics
-- SELECT
--     COUNT(*) AS total_transactions,
--     ROUND(SUM(revenue)::NUMERIC, 2) AS total_revenue,
--     ROUND(AVG(revenue)::NUMERIC, 2) AS avg_revenue,
--     ROUND(MIN(revenue)::NUMERIC, 2) AS min_revenue,
--     ROUND(MAX(revenue)::NUMERIC, 2) AS max_revenue
-- FROM fact_sales_daily;
'''