# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
payload = '''
-- ============================================================================
-- STAGE 2 METRICS: DAY-OVER-DAY AND ROLLING STATISTICS
-- ============================================================================
-- These metrics require only the base data from Stage 1
-- Run each metric SQL separately for better manageability

-- ============================================================================
-- METRIC 1: DOD (Day-Over-Day Change)
-- ============================================================================
-- Calculate day-over-day change for each metric
-- Formula: current_value - previous_day_value

DROP TABLE IF EXISTS fact_product_agg_daily_stage2 CASCADE;

CREATE TABLE fact_product_agg_daily_stage2 AS
SELECT * FROM fact_product_agg_daily_stage1;

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH metric_with_lag AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 1) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_day_value
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit', 'cost')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_dod' AS metric_key,
    COALESCE(metric_value - prev_day_value, 0) AS metric_value
FROM metric_with_lag
WHERE prev_day_value IS NOT NULL;  -- Skip first day (no previous value)

-- ============================================================================
-- METRIC 2: DOD Percentage (Day-Over-Day Percentage Change)
-- ============================================================================
-- Calculate day-over-day percentage change
-- Formula: ((current_value - previous_day_value) / previous_day_value) * 100

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH metric_with_lag AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 1) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_day_value
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_dod_pct' AS metric_key,
    CASE 
        WHEN prev_day_value = 0 THEN 0
        ELSE ((metric_value - prev_day_value) / NULLIF(prev_day_value, 0)) * 100
    END AS metric_value
FROM metric_with_lag
WHERE prev_day_value IS NOT NULL;

-- ============================================================================
-- METRIC 3: WOW (Week-Over-Week Change)
-- ============================================================================
-- Calculate week-over-week change (7 days back)
-- Formula: current_value - value_7_days_ago

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH metric_with_lag AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 7) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_week_value
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_wow' AS metric_key,
    COALESCE(metric_value - prev_week_value, 0) AS metric_value
FROM metric_with_lag
WHERE prev_week_value IS NOT NULL;

-- ============================================================================
-- METRIC 4: STD_10D (10-Day Rolling Standard Deviation)
-- ============================================================================
-- Calculate rolling 10-day standard deviation
-- Useful for volatility analysis

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH rolling_window AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        STDDEV(metric_value) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date 
            ROWS BETWEEN 9 PRECEDING AND CURRENT ROW
        ) AS std_10d
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_std_10d' AS metric_key,
    COALESCE(std_10d, 0) AS metric_value
FROM rolling_window;

-- ============================================================================
-- METRIC 5: AVG_10D (10-Day Rolling Average)
-- ============================================================================
-- Calculate rolling 10-day average
-- Smooths out daily fluctuations

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH rolling_window AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        AVG(metric_value) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date 
            ROWS BETWEEN 9 PRECEDING AND CURRENT ROW
        ) AS avg_10d
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_avg_10d' AS metric_key,
    COALESCE(avg_10d, 0) AS metric_value
FROM rolling_window;

-- ============================================================================
-- METRIC 6: MIN_10D (10-Day Rolling Minimum)
-- ============================================================================
-- Calculate rolling 10-day minimum

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH rolling_window AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        MIN(metric_value) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date 
            ROWS BETWEEN 9 PRECEDING AND CURRENT ROW
        ) AS min_10d
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_min_10d' AS metric_key,
    COALESCE(min_10d, 0) AS metric_value
FROM rolling_window;

-- ============================================================================
-- METRIC 7: MAX_10D (10-Day Rolling Maximum)
-- ============================================================================
-- Calculate rolling 10-day maximum

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH rolling_window AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        MAX(metric_value) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date 
            ROWS BETWEEN 9 PRECEDING AND CURRENT ROW
        ) AS max_10d
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_max_10d' AS metric_key,
    COALESCE(max_10d, 0) AS metric_value
FROM rolling_window;

-- ============================================================================
-- METRIC 8: SUM_10D (10-Day Rolling Sum)
-- ============================================================================
-- Calculate rolling 10-day sum
-- Useful for "last 10 days total" metrics

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH rolling_window AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        SUM(metric_value) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date 
            ROWS BETWEEN 9 PRECEDING AND CURRENT ROW
        ) AS sum_10d
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_sum_10d' AS metric_key,
    COALESCE(sum_10d, 0) AS metric_value
FROM rolling_window;

-- ============================================================================
-- METRIC 9: MTD (Month-To-Date)
-- ============================================================================
-- Calculate month-to-date cumulative sum

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH mtd_calc AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        SUM(metric_value) OVER (
            PARTITION BY 
                dim_key_grouping, 
                dim_value, 
                metric_key,
                DATE_TRUNC('month', date)
            ORDER BY date 
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS mtd_sum
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_mtd' AS metric_key,
    COALESCE(mtd_sum, 0) AS metric_value
FROM mtd_calc;

-- ============================================================================
-- METRIC 10: YTD (Year-To-Date)
-- ============================================================================
-- Calculate year-to-date cumulative sum

INSERT INTO fact_product_agg_daily_stage2 (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH ytd_calc AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        SUM(metric_value) OVER (
            PARTITION BY 
                dim_key_grouping, 
                dim_value, 
                metric_key,
                DATE_TRUNC('year', date)
            ORDER BY date 
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS ytd_sum
    FROM fact_product_agg_daily_stage1
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_ytd' AS metric_key,
    COALESCE(ytd_sum, 0) AS metric_value
FROM ytd_calc;

-- Verify Stage 2 data
--SELECT
--    metric_key,
--    COUNT(*) AS record_count,
--    MIN(date) AS min_date,
--    MAX(date) AS max_date,
--    AVG(metric_value) AS avg_value
--FROM fact_product_agg_daily_stage2
--GROUP BY metric_key
--ORDER BY metric_key;

-- Verify Stage 2 data
--SELECT *
--FROM fact_product_agg_daily_stage2
--LIMIT 100

'''