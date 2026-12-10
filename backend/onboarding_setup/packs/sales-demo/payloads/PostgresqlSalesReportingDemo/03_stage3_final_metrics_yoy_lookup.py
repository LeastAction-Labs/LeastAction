# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
payload = '''
-- ============================================================================
-- STAGE 3 (FINAL): YEAR-OVER-YEAR AND LOOKUP METRICS
-- ============================================================================
-- These metrics require Stage 2 data (especially DOD metrics)
-- This creates the final table: fact_product_agg_daily

DROP TABLE IF EXISTS fact_product_agg_daily CASCADE;

CREATE TABLE fact_product_agg_daily AS
SELECT * FROM fact_product_agg_daily_stage2;

ALTER TABLE fact_product_agg_daily 
ADD PRIMARY KEY (date, dim_key_grouping, dim_value, metric_key);

CREATE INDEX idx_final_date ON fact_product_agg_daily(date);
CREATE INDEX idx_final_grouping ON fact_product_agg_daily(dim_key_grouping);
CREATE INDEX idx_final_metric ON fact_product_agg_daily(metric_key);



-- ============================================================================
-- METRIC 1: YOY (Year-Over-Year Change)
-- ============================================================================
-- Calculate year-over-year change (365 days back)
-- Formula: current_value - value_365_days_ago

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH metric_with_lag AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_year_value
    FROM fact_product_agg_daily_stage2
    WHERE metric_key IN ('revenue', 'units_sold', 'profit', 'cost')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_yoy' AS metric_key,
    COALESCE(metric_value - prev_year_value, 0) AS metric_value
FROM metric_with_lag
WHERE prev_year_value IS NOT NULL;

-- ============================================================================
-- METRIC 2: YOY Percentage
-- ============================================================================
-- Calculate year-over-year percentage change

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH metric_with_lag AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_year_value
    FROM fact_product_agg_daily_stage2
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_yoy_pct' AS metric_key,
    CASE 
        WHEN prev_year_value = 0 THEN 0
        ELSE ((metric_value - prev_year_value) / NULLIF(prev_year_value, 0)) * 100
    END AS metric_value
FROM metric_with_lag
WHERE prev_year_value IS NOT NULL;

-- ============================================================================
-- METRIC 3: DODLY (Day-Over-Day Last Year)
-- ============================================================================
-- Compare today's DOD with DOD from same day last year
-- This requires the DOD metric from Stage 2

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH dod_current AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS dod_last_year
    FROM fact_product_agg_daily_stage2
    WHERE metric_key LIKE '%_dod' 
      AND metric_key NOT LIKE '%_dod_pct'
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    REPLACE(metric_key, '_dod', '_dodly') AS metric_key,
    COALESCE(metric_value - dod_last_year, 0) AS metric_value
FROM dod_current
WHERE dod_last_year IS NOT NULL;

-- ============================================================================
-- METRIC 4: DODLY Percentage
-- ============================================================================
-- Percentage change in DOD compared to last year's DOD

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH dod_current AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS dod_last_year
    FROM fact_product_agg_daily_stage2
    WHERE metric_key LIKE '%_dod' 
      AND metric_key NOT LIKE '%_dod_pct'
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    REPLACE(metric_key, '_dod', '_dodly_pct') AS metric_key,
    CASE 
        WHEN dod_last_year = 0 THEN 0
        ELSE ((metric_value - dod_last_year) / NULLIF(ABS(dod_last_year), 0)) * 100
    END AS metric_value
FROM dod_current
WHERE dod_last_year IS NOT NULL;

-- ============================================================================
-- METRIC 5: STD_10D_YOY (10-Day STD Year-Over-Year)
-- ============================================================================
-- Compare current 10-day volatility to last year's

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH std_current AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS std_last_year
    FROM fact_product_agg_daily_stage2
    WHERE metric_key LIKE '%_std_10d'
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    REPLACE(metric_key, '_std_10d', '_std_10d_yoy') AS metric_key,
    COALESCE(metric_value - std_last_year, 0) AS metric_value
FROM std_current
WHERE std_last_year IS NOT NULL;

-- ============================================================================
-- METRIC 6: AVG_10D_VS_YOY (Compare 10-Day Average to Last Year)
-- ============================================================================
-- Compare current 10-day average to last year's same period

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH avg_current AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS avg_last_year
    FROM fact_product_agg_daily_stage2
    WHERE metric_key LIKE '%_avg_10d'
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    REPLACE(metric_key, '_avg_10d', '_avg_10d_yoy') AS metric_key,
    COALESCE(metric_value - avg_last_year, 0) AS metric_value
FROM avg_current
WHERE avg_last_year IS NOT NULL;

-- ============================================================================
-- METRIC 7: PREV_YEAR_SAME_DATE (Lookup Last Year's Value)
-- ============================================================================
-- Simple lookup of last year's value for the same date

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH prev_year_lookup AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_year_value
    FROM fact_product_agg_daily_stage2
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_ly' AS metric_key,
    COALESCE(prev_year_value, 0) AS metric_value
FROM prev_year_lookup
WHERE prev_year_value IS NOT NULL;

-- ============================================================================
-- METRIC 8: PREV_WEEK_SAME_DAY (Lookup Last Week's Same Day)
-- ============================================================================
-- Lookup value from same day of week, previous week

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH prev_week_lookup AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        LAG(metric_value, 7) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS prev_week_value
    FROM fact_product_agg_daily_stage2
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_lw' AS metric_key,
    COALESCE(prev_week_value, 0) AS metric_value
FROM prev_week_lookup
WHERE prev_week_value IS NOT NULL;

-- ============================================================================
-- METRIC 9: MTD_YOY (Month-to-Date Year-Over-Year)
-- ============================================================================
-- Compare current MTD to last year's MTD for same period

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH mtd_current AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS mtd_last_year
    FROM fact_product_agg_daily_stage2
    WHERE metric_key LIKE '%_mtd'
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    REPLACE(metric_key, '_mtd', '_mtd_yoy') AS metric_key,
    COALESCE(metric_value - mtd_last_year, 0) AS metric_value
FROM mtd_current
WHERE mtd_last_year IS NOT NULL;

-- ============================================================================
-- METRIC 10: YTD_YOY (Year-to-Date Year-Over-Year)
-- ============================================================================
-- Compare current YTD to last year's YTD for same period

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH ytd_current AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        metric_value,
        LAG(metric_value, 365) OVER (
            PARTITION BY dim_key_grouping, dim_value, metric_key 
            ORDER BY date
        ) AS ytd_last_year
    FROM fact_product_agg_daily_stage2
    WHERE metric_key LIKE '%_ytd'
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    REPLACE(metric_key, '_ytd', '_ytd_yoy') AS metric_key,
    COALESCE(metric_value - ytd_last_year, 0) AS metric_value
FROM ytd_current
WHERE ytd_last_year IS NOT NULL;

-- ============================================================================
-- METRIC 11: RANK_DAILY (Daily Rank within Group)
-- ============================================================================
-- Rank each dimension value within its grouping for each day

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH ranked AS (
    SELECT 
        date,
        dim_key,
        dim_key_grouping,
        dim_value,
        metric_key,
        RANK() OVER (
            PARTITION BY date, dim_key_grouping, metric_key
            ORDER BY metric_value DESC
        ) AS rank_value
    FROM fact_product_agg_daily_stage2
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_rank' AS metric_key,
    rank_value AS metric_value
FROM ranked;

-- ============================================================================
-- METRIC 12: PENETRATION (Metric as % of Total)
-- ============================================================================
-- Calculate what % this dimension represents of the total

INSERT INTO fact_product_agg_daily (date, dim_key, dim_key_grouping, dim_value, metric_key, metric_value)
WITH totals AS (
    SELECT 
        date,
        dim_key_grouping,
        metric_key,
        SUM(metric_value) AS total_value
    FROM fact_product_agg_daily_stage2
    WHERE metric_key IN ('revenue', 'units_sold', 'profit')
    GROUP BY date, dim_key_grouping, metric_key
),
with_totals AS (
    SELECT 
        f.date,
        f.dim_key,
        f.dim_key_grouping,
        f.dim_value,
        f.metric_key,
        f.metric_value,
        t.total_value
    FROM fact_product_agg_daily_stage2 f
    INNER JOIN totals t 
        ON f.date = t.date 
        AND f.dim_key_grouping = t.dim_key_grouping 
        AND f.metric_key = t.metric_key
    WHERE f.metric_key IN ('revenue', 'units_sold', 'profit')
)
SELECT 
    date,
    dim_key,
    dim_key_grouping,
    dim_value,
    metric_key || '_pct_of_total' AS metric_key,
    CASE 
        WHEN total_value = 0 THEN 0
        ELSE (metric_value / NULLIF(total_value, 0)) * 100
    END AS metric_value
FROM with_totals;

-- ============================================================================
-- Final Verification
-- ============================================================================

-- -- Count records per metric
-- SELECT
--     metric_key,
--     COUNT(*) AS record_count,
--     MIN(date) AS min_date,
--     MAX(date) AS max_date,
--     ROUND(AVG(metric_value)::NUMERIC, 2) AS avg_value,
--     ROUND(MIN(metric_value)::NUMERIC, 2) AS min_value,
--     ROUND(MAX(metric_value)::NUMERIC, 2) AS max_value
-- FROM fact_product_agg_daily
-- GROUP BY metric_key
-- ORDER BY metric_key;
--
-- -- Summary statistics
-- SELECT
--     COUNT(DISTINCT date) AS total_dates,
--     COUNT(DISTINCT dim_key_grouping) AS total_groupings,
--     COUNT(DISTINCT dim_value) AS total_dim_values,
--     COUNT(DISTINCT metric_key) AS total_metrics,
--     COUNT(*) AS total_records
-- FROM fact_product_agg_daily;
--
-- -- Sample data
-- SELECT *
-- FROM fact_product_agg_daily
-- WHERE date = (SELECT MAX(date) FROM fact_product_agg_daily)
-- LIMIT 20;
'''