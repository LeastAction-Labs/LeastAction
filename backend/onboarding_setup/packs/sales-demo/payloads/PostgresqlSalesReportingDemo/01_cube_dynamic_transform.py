# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
payload = '''
-- ============================================================================
-- CONFIGURATION TABLE FOR CUBE GENERATION
-- ============================================================================
-- This table controls which dimension combinations to generate
-- Prevents data explosion by filtering unwanted combinations

DROP TABLE IF EXISTS dim_cube_config CASCADE;

CREATE TABLE dim_cube_config (
    config_id SERIAL PRIMARY KEY,
    config_name VARCHAR(100) NOT NULL UNIQUE,
    dimension_order INTEGER NOT NULL,  -- Order in which to evaluate (lower = higher priority)
    dimension_name VARCHAR(50) NOT NULL,
    dimension_column VARCHAR(50) NOT NULL,  -- Column name in fact table
    include_in_cube BOOLEAN DEFAULT TRUE,
    is_required BOOLEAN DEFAULT FALSE,  -- If true, must have a value (no NULL in CUBE)
    filter_values TEXT[],  -- Optional: only include these specific values
    exclude_values TEXT[],  -- Optional: exclude these specific values
    max_cardinality INTEGER,  -- Optional: max distinct values allowed
    description TEXT,
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Insert dimension configuration
-- Order matters: dimensions with lower order get higher priority in filtering
INSERT INTO dim_cube_config (config_name, dimension_order, dimension_name, dimension_column, include_in_cube, is_required, description) VALUES
('product', 1, 'product', 'product_name', TRUE, FALSE, 'Product dimension - always include'),
('category', 2, 'category', 'category_name', TRUE, FALSE, 'Category dimension'),
('region', 3, 'region', 'region_name', TRUE, FALSE, 'Region dimension'),
('sub_region', 4, 'sub_region', 'sub_region_name', TRUE, FALSE, 'Sub-region dimension - drill down from region'),
('store', 5, 'store', 'store_name', FALSE, FALSE, 'Store dimension - excluded by default to reduce cardinality');

-- Optional: Add filtering rules
-- Example: Only include specific products
-- UPDATE dim_cube_config 
-- SET filter_values = ARRAY['Product A', 'Product B', 'Product C']
-- WHERE config_name = 'product';

-- Example: Exclude test stores
-- UPDATE dim_cube_config 
-- SET exclude_values = ARRAY['Store Test', 'Store Demo']
-- WHERE config_name = 'store';

-- Example: Set max cardinality to prevent explosion
-- UPDATE dim_cube_config 
-- SET max_cardinality = 100
-- WHERE config_name = 'customer';

CREATE INDEX idx_cube_config_active ON dim_cube_config(active);
CREATE INDEX idx_cube_config_order ON dim_cube_config(dimension_order);

-- ============================================================================
-- CUBE FILTER RULES TABLE
-- ============================================================================
-- Define rules for which CUBE combinations to keep/exclude

DROP TABLE IF EXISTS dim_cube_filter_rules CASCADE;

CREATE TABLE dim_cube_filter_rules (
    rule_id SERIAL PRIMARY KEY,
    rule_name VARCHAR(100) NOT NULL,
    rule_type VARCHAR(20) NOT NULL,  -- 'KEEP' or 'EXCLUDE'
    rule_order INTEGER NOT NULL,  -- Order of evaluation
    dimension_pattern JSONB NOT NULL,  -- Pattern to match, e.g. {"product": "NOT NULL", "category": "NULL"}
    description TEXT,
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Insert filter rules
-- Rule: Keep combinations where product is specified (no product-level NULL)
INSERT INTO dim_cube_filter_rules (rule_name, rule_type, rule_order, dimension_pattern, description) VALUES
('require_product', 'KEEP', 1, '{"product": "NOT NULL"}', 'Always require product dimension - no product=NULL combinations'),
('no_subregion_without_region', 'EXCLUDE', 2, '{"region": "NULL", "sub_region": "NOT NULL"}', 'Cannot have sub-region without region'),
('no_store_without_region', 'EXCLUDE', 3, '{"region": "NULL", "store": "NOT NULL"}', 'Cannot have store without region');

-- Example additional rules (commented out):
-- Keep only specific patterns
-- INSERT INTO dim_cube_filter_rules (rule_name, rule_type, rule_order, dimension_pattern, description) VALUES
-- ('product_category_only', 'KEEP', 10, '{"product": "NOT NULL", "category": "NOT NULL", "region": "NULL"}', 'Keep product+category aggregates');

CREATE INDEX idx_cube_rules_active ON dim_cube_filter_rules(active);
CREATE INDEX idx_cube_rules_order ON dim_cube_filter_rules(rule_order);

-- ============================================================================
-- HELPER FUNCTION: Generate dim_key_grouping from CUBE result
-- ============================================================================

CREATE OR REPLACE FUNCTION generate_dim_key_grouping(
    p_product TEXT,
    p_category TEXT,
    p_region TEXT,
    p_sub_region TEXT,
    p_store TEXT
) RETURNS TEXT AS $$
DECLARE
    result TEXT := '';
BEGIN
    -- Build hierarchical key with ::dim placeholder for NULLs
    result := COALESCE(p_product, 'dim_product');
    result := result || '::' || COALESCE(p_category, 'dim_category');
    result := result || '::' || COALESCE(p_region, 'dim_region');
    result := result || '::' || COALESCE(p_sub_region, 'dim_subregion');
    result := result || '::' || COALESCE(p_store, 'dim_store');
    
    RETURN result;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- ============================================================================
-- HELPER FUNCTION: Generate dim_value from actual values
-- ============================================================================

CREATE OR REPLACE FUNCTION generate_dim_value(
    p_product TEXT,
    p_category TEXT,
    p_region TEXT,
    p_sub_region TEXT,
    p_store TEXT
) RETURNS TEXT AS $$
DECLARE
    result TEXT := '';
    parts TEXT[] := ARRAY[]::TEXT[];
BEGIN
    -- Only include non-NULL values
    IF p_product IS NOT NULL THEN parts := array_append(parts, p_product); END IF;
    IF p_category IS NOT NULL THEN parts := array_append(parts, p_category); END IF;
    IF p_region IS NOT NULL THEN parts := array_append(parts, p_region); END IF;
    IF p_sub_region IS NOT NULL THEN parts := array_append(parts, p_sub_region); END IF;
    IF p_store IS NOT NULL THEN parts := array_append(parts, p_store); END IF;
    
    result := array_to_string(parts, '::', '');
    
    RETURN result;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- ============================================================================
-- HELPER FUNCTION: Check if CUBE combination passes filter rules
-- ============================================================================

CREATE OR REPLACE FUNCTION passes_cube_filters(
    p_product TEXT,
    p_category TEXT,
    p_region TEXT,
    p_sub_region TEXT,
    p_store TEXT
) RETURNS BOOLEAN AS $$
DECLARE
    v_passes BOOLEAN := TRUE;
    v_rule RECORD;
BEGIN
    -- Check each active filter rule in order
    FOR v_rule IN 
        SELECT rule_type, dimension_pattern 
        FROM dim_cube_filter_rules 
        WHERE active = TRUE 
        ORDER BY rule_order
    LOOP
        -- For EXCLUDE rules: if pattern matches, reject
        IF v_rule.rule_type = 'EXCLUDE' THEN
            IF (
                -- Check each dimension in pattern
                (v_rule.dimension_pattern->>'product' = 'NULL' AND p_product IS NULL OR
                 v_rule.dimension_pattern->>'product' = 'NOT NULL' AND p_product IS NOT NULL OR
                 v_rule.dimension_pattern->>'product' IS NULL) AND
                (v_rule.dimension_pattern->>'category' = 'NULL' AND p_category IS NULL OR
                 v_rule.dimension_pattern->>'category' = 'NOT NULL' AND p_category IS NOT NULL OR
                 v_rule.dimension_pattern->>'category' IS NULL) AND
                (v_rule.dimension_pattern->>'region' = 'NULL' AND p_region IS NULL OR
                 v_rule.dimension_pattern->>'region' = 'NOT NULL' AND p_region IS NOT NULL OR
                 v_rule.dimension_pattern->>'region' IS NULL) AND
                (v_rule.dimension_pattern->>'sub_region' = 'NULL' AND p_sub_region IS NULL OR
                 v_rule.dimension_pattern->>'sub_region' = 'NOT NULL' AND p_sub_region IS NOT NULL OR
                 v_rule.dimension_pattern->>'sub_region' IS NULL) AND
                (v_rule.dimension_pattern->>'store' = 'NULL' AND p_store IS NULL OR
                 v_rule.dimension_pattern->>'store' = 'NOT NULL' AND p_store IS NOT NULL OR
                 v_rule.dimension_pattern->>'store' IS NULL)
            ) THEN
                RETURN FALSE;  -- Exclude this combination
            END IF;
        END IF;
        
        -- For KEEP rules: if pattern matches, keep (set flag)
        -- For KEEP rules: if NO patterns match by end, reject
        -- (Implementation can be extended)
    END LOOP;
    
    RETURN TRUE;
END;
$$ LANGUAGE plpgsql STABLE;

-- ============================================================================
-- STAGE 1: TRANSFORM TO KEY-VALUE STRUCTURE USING CUBE
-- ============================================================================

DROP TABLE IF EXISTS fact_product_agg_daily_stage1 CASCADE;

CREATE TABLE fact_product_agg_daily_stage1 (
    date DATE NOT NULL,
    dim_key VARCHAR(200) NOT NULL,
    dim_key_grouping VARCHAR(200) NOT NULL,
    dim_value VARCHAR(500) NOT NULL,
    metric_key VARCHAR(50) NOT NULL,
    metric_value DECIMAL(15,2) NOT NULL,
    cube_level INTEGER,  -- How many dimensions are aggregated (NULLs in CUBE)
    PRIMARY KEY (date, dim_key_grouping, dim_value, metric_key)
);

-- Generate all CUBE combinations with filtering
INSERT INTO fact_product_agg_daily_stage1
WITH 
-- Get active dimensions configuration
active_dims AS (
    SELECT 
        dimension_name,
        dimension_column,
        dimension_order,
        include_in_cube,
        is_required,
        filter_values,
        exclude_values
    FROM dim_cube_config
    WHERE active = TRUE
    ORDER BY dimension_order
),
-- Apply dimension filters to base data
filtered_base AS (
    SELECT 
        sale_date,
        product_name,
        category_name,
        region_name,
        sub_region_name,
        store_name,
        SUM(revenue) AS total_revenue,
        SUM(units_sold) AS total_units,
        SUM(cost) AS total_cost,
        SUM(discount_amount) AS total_discount
    FROM fact_sales_daily
    -- Apply filter_values and exclude_values from config
    -- (Simplified - in production, use dynamic SQL or more complex logic)
    GROUP BY 
        sale_date,
        product_name,
        category_name,
        region_name,
        sub_region_name,
        store_name
),
-- Generate CUBE of all dimension combinations
cubed_data AS (
    SELECT 
        sale_date,
        product_name,
        category_name,
        region_name,
        sub_region_name,
        store_name,
        SUM(total_revenue) AS total_revenue,
        SUM(total_units) AS total_units,
        SUM(total_cost) AS total_cost,
        SUM(total_discount) AS total_discount,
        -- Count how many dimensions are NULL (aggregation level)
        (CASE WHEN product_name IS NULL THEN 1 ELSE 0 END +
         CASE WHEN category_name IS NULL THEN 1 ELSE 0 END +
         CASE WHEN region_name IS NULL THEN 1 ELSE 0 END +
         CASE WHEN sub_region_name IS NULL THEN 1 ELSE 0 END +
         CASE WHEN store_name IS NULL THEN 1 ELSE 0 END) AS cube_level
    FROM filtered_base
    GROUP BY CUBE(
        sale_date,
        product_name,
        category_name,
        region_name,
        sub_region_name,
        store_name
    )
    HAVING 
        -- Apply filter rules
        passes_cube_filters(
            product_name,
            category_name,
            region_name,
            sub_region_name,
            store_name
        ) = TRUE
        -- Exclude combinations based on config
        AND (
            -- If store not included in cube, exclude store-level combinations
            (SELECT include_in_cube FROM dim_cube_config WHERE dimension_name = 'store') = TRUE
            OR store_name IS NULL
        )
        -- Exclude full aggregation (all NULLs) - usually not needed
        AND NOT (
            product_name IS NULL AND 
            category_name IS NULL AND 
            region_name IS NULL AND 
            sub_region_name IS NULL AND 
            store_name IS NULL
        )
),
-- Transform to key-value structure
transformed AS (
    -- Revenue metric
    SELECT 
        sale_date AS date,
        'dim_product::dim_category::dim_region::dim_subregion::dim_store' AS dim_key,
        generate_dim_key_grouping(product_name, category_name, region_name, sub_region_name, store_name) AS dim_key_grouping,
        generate_dim_value(product_name, category_name, region_name, sub_region_name, store_name) AS dim_value,
        'revenue' AS metric_key,
        total_revenue AS metric_value,
        cube_level
    FROM cubed_data
    
    UNION ALL
    
    -- Units sold metric
    SELECT 
        sale_date AS date,
        'dim_product::dim_category::dim_region::dim_subregion::dim_store' AS dim_key,
        generate_dim_key_grouping(product_name, category_name, region_name, sub_region_name, store_name) AS dim_key_grouping,
        generate_dim_value(product_name, category_name, region_name, sub_region_name, store_name) AS dim_value,
        'units_sold' AS metric_key,
        total_units AS metric_value,
        cube_level
    FROM cubed_data
    
    UNION ALL
    
    -- Cost metric
    SELECT 
        sale_date AS date,
        'dim_product::dim_category::dim_region::dim_subregion::dim_store' AS dim_key,
        generate_dim_key_grouping(product_name, category_name, region_name, sub_region_name, store_name) AS dim_key_grouping,
        generate_dim_value(product_name, category_name, region_name, sub_region_name, store_name) AS dim_value,
        'cost' AS metric_key,
        total_cost AS metric_value,
        cube_level
    FROM cubed_data
    
    UNION ALL
    
    -- Profit metric
    SELECT 
        sale_date AS date,
        'dim_product::dim_category::dim_region::dim_subregion::dim_store' AS dim_key,
        generate_dim_key_grouping(product_name, category_name, region_name, sub_region_name, store_name) AS dim_key_grouping,
        generate_dim_value(product_name, category_name, region_name, sub_region_name, store_name) AS dim_value,
        'profit' AS metric_key,
        total_revenue - total_cost AS metric_value,
        cube_level
    FROM cubed_data
    
    UNION ALL
    
    -- Discount metric
    SELECT 
        sale_date AS date,
        'dim_product::dim_category::dim_region::dim_subregion::dim_store' AS dim_key,
        generate_dim_key_grouping(product_name, category_name, region_name, sub_region_name, store_name) AS dim_key_grouping,
        generate_dim_value(product_name, category_name, region_name, sub_region_name, store_name) AS dim_value,
        'discount' AS metric_key,
        total_discount AS metric_value,
        cube_level
    FROM cubed_data
)
SELECT * FROM transformed where date is not null;

CREATE INDEX idx_stage1_date ON fact_product_agg_daily_stage1(date);
CREATE INDEX idx_stage1_grouping ON fact_product_agg_daily_stage1(dim_key_grouping);
CREATE INDEX idx_stage1_metric ON fact_product_agg_daily_stage1(metric_key);
CREATE INDEX idx_stage1_cube_level ON fact_product_agg_daily_stage1(cube_level);

-- ============================================================================
-- VERIFICATION QUERIES
-- ============================================================================

-- Show cube combinations generated
-- SELECT
--     cube_level,
--     COUNT(*) AS combination_count,
--     COUNT(DISTINCT dim_key_grouping) AS unique_groupings,
--     AVG(metric_value) AS avg_value
-- FROM fact_product_agg_daily_stage1
-- WHERE metric_key = 'revenue'
-- GROUP BY cube_level
-- ORDER BY cube_level;
--
-- -- Show sample groupings at each cube level
-- SELECT DISTINCT
--     cube_level,
--     dim_key_grouping,
--     dim_value
-- FROM fact_product_agg_daily_stage1
-- WHERE metric_key = 'revenue'
--   AND date = (SELECT MAX(date) FROM fact_product_agg_daily_stage1)
-- ORDER BY cube_level, dim_key_grouping
-- LIMIT 50;
--
-- -- Show total records
-- SELECT
--     'Total Records' AS metric,
--     COUNT(*) AS count
-- FROM fact_product_agg_daily_stage1
-- UNION ALL
-- SELECT
--     'Unique Groupings',
--     COUNT(DISTINCT dim_key_grouping)
-- FROM fact_product_agg_daily_stage1
-- UNION ALL
-- SELECT
--     'Unique Dim Values',
--     COUNT(DISTINCT dim_value)
-- FROM fact_product_agg_daily_stage1
-- UNION ALL
-- SELECT
--     'Date Range (days)',
--     COUNT(DISTINCT date)
-- FROM fact_product_agg_daily_stage1;
--
-- -- Show sample
-- SELECT *
-- FROM fact_product_agg_daily_stage1
--  where metric_key <> 'revenue' and cube_level = 1
-- LIMIT 50;
--
--
-- SELECT *
-- FROM fact_product_agg_daily_stage1
-- where metric_key = 'revenue'  and cube_level = 1
-- LIMIT 50;
--
'''