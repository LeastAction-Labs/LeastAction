# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Source License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
#
# LeastAction's own website-metrics reporting pipeline: S3 (gzip NDJSON event files) ->
# PostgreSQL (raw JSONB landing) -> aggregation -> HTML dashboard report.
# The real S3 event schema is not yet known - every JSONB field accessor below is a
# placeholder guess. See guide_docs for the full "known placeholders" list.
payloads = {
    "00_load_website_events.py": """\
/*
{
  "name": "00_load_website_events.py",
  "frequency": "0 * * * *",
  "operator_name": "S3ToLeastActionPostgres",
  "connection_name": "leastaction-metrics-s3",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {}
}
*/
{
  "source_bucket": "",
  "source_prefix": "",
  "target_schema": "leastaction_metrics",
  "target_table": "raw_website_events",
  "create_table_if_missing": true,
  "batch_size": 500
}
""",

    "00b_events_contract.sql": """\
/*
{
  "name": "00b_events_contract.sql",
  "frequency": "0 * * * *",
  "operator_name": "PostgresqlExecuteSQL",
  "connection_name": "leastaction-metrics-postgres",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {
    "pre_actions": [
      {
        "name": "LeastActionCheckIfParentsAreDone",
        "action_variables": {
          "parents": [
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "00_load_website_events.py"
            }
          ]
        }
      }
    ]
  }
}
*/
-- Data contract gate for step 00's output. PLACEHOLDER: replace with real data-contract
-- checks (row-count thresholds, required JSONB keys, freshness, etc.) once the event
-- schema is confirmed. This is a liveness check only - it just confirms the table exists
-- and can be read.
--
-- NOTE: PostgresqlExecuteSQL rejects top-level SELECT statements (see its
-- _validate_sql_statement allowlist: INSERT/UPDATE/DELETE/CREATE/ALTER/DROP/TRUNCATE/
-- GRANT/REVOKE/COMMENT only), so the liveness check is materialized into a tiny gate
-- table via CREATE TABLE ... AS SELECT instead of a bare SELECT.
DROP TABLE IF EXISTS leastaction_metrics._contract_check_00b;
CREATE TABLE leastaction_metrics._contract_check_00b AS
SELECT COUNT(*) AS row_count
FROM leastaction_metrics.raw_website_events;
""",

    "01_daily_visit_agg.sql": """\
/*
{
  "name": "01_daily_visit_agg.sql",
  "frequency": "0 * * * *",
  "operator_name": "PostgresqlExecuteSQL",
  "connection_name": "leastaction-metrics-postgres",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {
    "pre_actions": [
      {
        "name": "LeastActionCheckIfParentsAreDone",
        "action_variables": {
          "parents": [
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "00b_events_contract.sql"
            }
          ]
        }
      }
    ]
  }
}
*/
-- PLACEHOLDER FIELD NAMES: event_data->>'timestamp' and event_data->>'page' are guesses
-- at the real event JSONB shape. Correct these once actual S3 event payloads have been
-- inspected (see step 00's operator publisher_notes).
DROP TABLE IF EXISTS leastaction_metrics.daily_visit_agg;
CREATE TABLE leastaction_metrics.daily_visit_agg AS
SELECT
    (event_data ->> 'timestamp')::date AS visit_date,
    COUNT(*) AS visit_count
FROM leastaction_metrics.raw_website_events
WHERE event_data ->> 'timestamp' IS NOT NULL
GROUP BY (event_data ->> 'timestamp')::date
ORDER BY visit_date;
""",

    "02_rolling_metrics.sql": """\
/*
{
  "name": "02_rolling_metrics.sql",
  "frequency": "0 * * * *",
  "operator_name": "PostgresqlExecuteSQL",
  "connection_name": "leastaction-metrics-postgres",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {
    "pre_actions": [
      {
        "name": "LeastActionCheckIfParentsAreDone",
        "action_variables": {
          "parents": [
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "01_daily_visit_agg.sql"
            }
          ]
        }
      }
    ]
  }
}
*/
-- PLACEHOLDER: builds day-over-day delta on top of the placeholder columns from step 01
-- (visit_date, visit_count). Trailing-30-day filter is also a placeholder window - adjust
-- once real reporting requirements are known.
DROP TABLE IF EXISTS leastaction_metrics.rolling_metrics;
CREATE TABLE leastaction_metrics.rolling_metrics AS
SELECT
    visit_date,
    visit_count,
    LAG(visit_count) OVER (ORDER BY visit_date) AS prev_day_visit_count,
    visit_count - LAG(visit_count) OVER (ORDER BY visit_date) AS visit_count_dod_delta
FROM leastaction_metrics.daily_visit_agg
WHERE visit_date >= (SELECT MAX(visit_date) FROM leastaction_metrics.daily_visit_agg) - INTERVAL '30 days'
ORDER BY visit_date;
""",

    "02b_top_pages.sql": """\
/*
{
  "name": "02b_top_pages.sql",
  "frequency": "0 * * * *",
  "operator_name": "PostgresqlExecuteSQL",
  "connection_name": "leastaction-metrics-postgres",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {
    "pre_actions": [
      {
        "name": "LeastActionCheckIfParentsAreDone",
        "action_variables": {
          "parents": [
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "01_daily_visit_agg.sql"
            }
          ]
        }
      }
    ]
  }
}
*/
-- Parallel branch off step 01 (not step 02 - top-pages does not depend on rolling_metrics).
-- PLACEHOLDER FIELD NAME: event_data->>'page' is a guess at the real event JSONB shape.
DROP TABLE IF EXISTS leastaction_metrics.top_pages;
CREATE TABLE leastaction_metrics.top_pages AS
SELECT
    event_data ->> 'page' AS page_path,
    COUNT(*) AS visit_count
FROM leastaction_metrics.raw_website_events
WHERE event_data ->> 'page' IS NOT NULL
GROUP BY event_data ->> 'page'
ORDER BY visit_count DESC
LIMIT 10;
""",

    "02c_report_fact.sql": """\
/*
{
  "name": "02c_report_fact.sql",
  "frequency": "0 * * * *",
  "operator_name": "PostgresqlExecuteSQL",
  "connection_name": "leastaction-metrics-postgres",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {
    "pre_actions": [
      {
        "name": "LeastActionCheckIfParentsAreDone",
        "action_variables": {
          "parents": [
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "02_rolling_metrics.sql"
            },
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "02b_top_pages.sql"
            }
          ]
        }
      }
    ]
  }
}
*/
-- Reshape the wide aggregation tables into the key-value (EAV) fact shape that
-- PostgresqlGenerateHtmlTableReport requires. That operator hard-codes its own
-- SELECT (see its load_data_from_database):
--     SELECT date, dim_key, dim_key_grouping, dim_value,
--            metric_key, metric_value, cube_level FROM <table> WHERE <date_filter>
-- so a wide table like daily_visit_agg cannot be read by it directly - every one
-- of those seven columns must exist.
--
-- This step unions the two parallel branches (rolling_metrics and top_pages) into
-- a single fact table so the dashboard renders BOTH, rather than only the daily
-- counts.
DROP TABLE IF EXISTS leastaction_metrics.report_fact;
CREATE TABLE leastaction_metrics.report_fact AS
-- Branch 1: daily visits + day-over-day delta, from 02_rolling_metrics.
-- dim_key_grouping 'total' = the site-wide (non-page-specific) rollup.
SELECT
    visit_date                              AS date,
    'dim_scope'                             AS dim_key,
    'total'                                 AS dim_key_grouping,
    'Site total'                            AS dim_value,
    'visits'                                AS metric_key,
    visit_count::numeric                    AS metric_value,
    0                                       AS cube_level
FROM leastaction_metrics.rolling_metrics
UNION ALL
SELECT
    visit_date,
    'dim_scope',
    'total',
    'Site total',
    'visits_dod_delta',
    COALESCE(visit_count_dod_delta, 0)::numeric,
    0
FROM leastaction_metrics.rolling_metrics
UNION ALL
-- Branch 2: top pages, from 02b_top_pages. top_pages has no date column of its
-- own (it aggregates the whole window), so each row is stamped with the latest
-- visit_date so it lands in the report's trailing window.
SELECT
    (SELECT MAX(visit_date) FROM leastaction_metrics.daily_visit_agg) AS date,
    'dim_page'                              AS dim_key,
    page_path                               AS dim_key_grouping,
    page_path                               AS dim_value,
    'visits'                                AS metric_key,
    visit_count::numeric                    AS metric_value,
    1                                       AS cube_level
FROM leastaction_metrics.top_pages
WHERE page_path IS NOT NULL;
""",

    "03_performance_dashboard_report.py": """\
/*
{
  "name": "03_performance_dashboard_report.py",
  "frequency": "0 * * * *",
  "operator_name": "PostgresqlGenerateHtmlTableReport",
  "connection_name": "leastaction-metrics-postgres",
  "partition": "{{partition}}",
  "config_name": [],
  "start_date": "2026-01-01",
  "end_date": "2026-12-31",
  "over_ride": true,
  "config": {},
  "actions": {
    "pre_actions": [
      {
        "name": "LeastActionCheckIfParentsAreDone",
        "action_variables": {
          "parents": [
            {
              "account_laui": "{{account_laui}}",
              "project_laui": "{{project_laui}}",
              "partition": "{{partition}}",
              "task_name": "02c_report_fact.sql"
            }
          ]
        }
      }
    ]
  }
}
*/
{
  "data": {
    "report_title": "Performance Dashboard",
    "output_table": "performance_dashboard_report",
    "query": {
      "table": "leastaction_metrics.report_fact",
      "date_filter": "date >= (SELECT MAX(date) FROM leastaction_metrics.report_fact) - INTERVAL '30 days'"
    },
    "metric_template": [
      {
        "display_name": "Daily visits (site total)",
        "dim_key_grouping": "total",
        "metric_key": "visits",
        "cell_format": "{value:,.0f}"
      },
      {
        "display_name": "Day-over-day change",
        "dim_key_grouping": "total",
        "metric_key": "visits_dod_delta",
        "cell_format": "{value:+,.0f}"
      },
      {
        "display_name": "Top pages by visits",
        "dim_key_grouping": "*",
        "metric_key": "visits",
        "cell_format": "{value:,.0f}"
      }
    ],
    "output_parent_laui": "{{output_parent_laui}}"
  }
}
""",
}

skills = {
    "00_load_website_events.md": """\
# Step 0 — Load Website Events from S3

Loads gzip-compressed NDJSON event files from the configured analytics bucket into
`leastaction_metrics.raw_website_events` (PostgreSQL) using the `S3ToLeastActionPostgres`
operator. Each JSON line becomes one row with the full parsed object stored in a JSONB
`event_data` column, because the real event schema is not yet known.

## Adapting this step
- Narrow `source_prefix` once events are organized under a known prefix (e.g. `events/2026/`).
- Once the event schema is confirmed, consider swapping the JSONB landing for typed columns
  by editing `S3ToLeastActionPostgres`'s `table_columns` payload field or a follow-up
  transform step.
- This operator does not deduplicate reprocessed S3 objects - see its `publisher_notes`.
""",

    "00b_events_contract.md": """\
# Step 0b — Events Data Contract (placeholder)

Gate task: confirms `leastaction_metrics.raw_website_events` exists and is queryable before
any aggregation runs. This is a liveness check ONLY, not a real data contract.

## Why it looks like this
`PostgresqlExecuteSQL` rejects top-level `SELECT` statements, so the check is materialized
into a small gate table (`_contract_check_00b`) via `CREATE TABLE ... AS SELECT` rather than
a bare `SELECT`.

## Adapting this step
Once the real event schema is known, replace this with real checks: minimum row-count
thresholds, required JSONB keys present, freshness (max `loaded_at` within N hours), etc.
Consider swapping to the `PostgresqlValidatorSQL` operator, which is built for exactly this
(YAML-defined checks with severities and an HTML report) instead of `PostgresqlExecuteSQL`.
""",

    "01_daily_visit_agg.md": """\
# Step 1 — Daily Visit Aggregation (placeholder fields)

Builds `leastaction_metrics.daily_visit_agg(visit_date, visit_count)` by grouping
`raw_website_events` rows by day, extracted from `event_data->>'timestamp'`.

## Placeholder field names
`event_data->>'timestamp'` is a guess. Once real S3 event payloads are inspected, correct
this to the actual timestamp field name (and confirm its format/timezone).

## Adapting this step
- To aggregate by a different grain (hour, week): change the `::date` cast / GROUP BY.
- To add more metrics (unique visitors, sessions): add columns backed by the real event
  fields once known (e.g. `COUNT(DISTINCT event_data->>'visitor_id')`).
""",

    "02_rolling_metrics.md": """\
# Step 2 — Rolling Metrics (placeholder fields/window)

Builds `leastaction_metrics.rolling_metrics` on top of `daily_visit_agg`: a day-over-day
delta via `LAG()` and a trailing 30-day filter.

## Dependency
Depends on `01_daily_visit_agg.sql` only (not `02b_top_pages.sql` - that is a parallel
branch off step 1).

## Adapting this step
- The 30-day trailing window is a placeholder - adjust once real reporting requirements
  (e.g. 90-day trend, YoY) are known.
- Add week-over-week / month-over-month deltas the same way once daily_visit_agg carries
  more than a single visit_count metric.
""",

    "02b_top_pages.md": """\
# Step 2b — Top Pages (placeholder field, parallel branch)

Builds `leastaction_metrics.top_pages(page_path, visit_count)`, the top 10 pages by visit
count, extracted from `event_data->>'page'`.

## Dependency
Depends on `01_daily_visit_agg.sql` (same parent as step 2) - this is a parallel branch off
the daily aggregation, not chained after `02_rolling_metrics.sql`.

## Placeholder field name
`event_data->>'page'` is a guess at the real event JSONB shape - correct once real S3 event
payloads are inspected.
""",

    "02c_report_fact.md": """\
# Step 2c — Reshape into the report fact table

Unions `rolling_metrics` (branch 1) and `top_pages` (branch 2) into
`leastaction_metrics.report_fact`, in the key-value (EAV) shape the report operator requires.

## Why this step exists
`PostgresqlGenerateHtmlTableReport` hard-codes its own SELECT and requires all seven of
`date`, `dim_key`, `dim_key_grouping`, `dim_value`, `metric_key`, `metric_value`,
`cube_level`. The wide aggregation tables from steps 1/2/2b have none of those column names,
so pointing the report directly at `daily_visit_agg` would fail at runtime. This step is the
adapter between the two shapes.

## Dependency
Waits on BOTH `02_rolling_metrics.sql` and `02b_top_pages.sql` — this is where the two
parallel branches rejoin, so the dashboard renders both site totals and top pages.

## Rows it emits
| dim_key | dim_key_grouping | metric_key | Source |
|---|---|---|---|
| `dim_scope` | `total` | `visits` | `rolling_metrics.visit_count` |
| `dim_scope` | `total` | `visits_dod_delta` | `rolling_metrics.visit_count_dod_delta` |
| `dim_page` | `<page_path>` | `visits` | `top_pages.visit_count` |

## Known simplification
`top_pages` has no date column of its own (it aggregates the whole window), so its rows are
all stamped with `MAX(visit_date)` to land inside the report's trailing window. If top-pages
ever needs a real per-day trend, make step 2b emit a date column and carry it through here.
""",

    "03_performance_dashboard_report.md": """\
# Step 3 — Performance Dashboard Report

Generates the final HTML dashboard via `PostgresqlGenerateHtmlTableReport`, reading from
`leastaction_metrics.report_fact` (built by step 2c).

## Dependency
Waits on `02c_report_fact.sql` only — that step already waits on both parallel branches, so
the two-parent join happens there rather than here.

## Layout
Three `metric_template` entries: daily visits (site total), day-over-day change, and top
pages. `dim_key_grouping: "*"` on the top-pages row is a wildcard matching each page path.

## Still to confirm with stakeholders
The three-row layout is a reasonable first pass at the Phase 1 metrics, not a designed
dashboard. Once someone confirms what the report should actually show — ordering, formatting,
whether weekly totals get their own row — adjust `metric_template` accordingly.

## Note on payload shape
`PostgresqlGenerateHtmlTableReport`'s `run()` reads `payload.get('data', {})` for its actual
config — the payload body here is wrapped in an outer `{"data": {...}}` object accordingly.
`date_filter` is a full SQL predicate string (not a shorthand like `"30d"`), because the
operator interpolates it directly into a WHERE clause.
""",
}

prompt = (
    "Build LeastAction's own website-metrics reporting pipeline: S3 (gzip-compressed NDJSON "
    "event files) -> PostgreSQL -> aggregation -> HTML dashboard report. Step 0 loads raw "
    "events from the configured analytics bucket into leastaction_metrics.raw_website_events "
    "via S3ToLeastActionPostgres. Step 0b is a data-contract gate (liveness check only, since "
    "the real event schema is unknown). Step 1 builds a daily visit aggregation from "
    "placeholder JSONB field accessors. Step 2 builds day-over-day rolling metrics off the "
    "daily aggregation. Step 2b builds a parallel top-pages aggregation off the same daily "
    "aggregation (not chained after step 2). Step 2c rejoins both branches and reshapes them "
    "into the key-value fact table PostgresqlGenerateHtmlTableReport requires. Step 3 "
    "generates the final HTML dashboard from that fact table. All JSONB field names in steps "
    "1/2/2b are explicit placeholders pending inspection of real S3 event data."
)

description = (
    "LeastAction's own website-metrics pipeline: S3 gzip NDJSON events -> PostgreSQL -> "
    "daily/rolling/top-pages aggregation -> HTML dashboard report. Seven steps chained by "
    "dependency, with a data-contract gate after ingestion, a parallel top-pages branch, and "
    "an EAV reshape step feeding the report. JSONB field names are placeholders pending real "
    "S3 event data."
)

guide_docs = """\
# LeastAction Metrics Pipeline Usecase

## What it does
Runs LeastAction's own website-metrics reporting pipeline end to end: S3 (gzip-compressed
NDJSON event files) -> PostgreSQL (raw JSONB landing) -> aggregation -> HTML dashboard report.

| Step | File | What it does |
|------|------|--------------|
| 0 | `00_load_website_events.py` | Loads gzip NDJSON events from S3 into `leastaction_metrics.raw_website_events` (JSONB) via `S3ToLeastActionPostgres` |
| 0b | `00b_events_contract.sql` | Data-contract gate - liveness check only (table exists and is readable) |
| 1 | `01_daily_visit_agg.sql` | Daily visit counts, grouped from placeholder `event_data->>'timestamp'` |
| 2 | `02_rolling_metrics.sql` | Day-over-day delta + trailing 30-day window on top of step 1 |
| 2b | `02b_top_pages.sql` | Top 10 pages by visit count, from placeholder `event_data->>'page'` - parallel branch off step 1 |
| 2c | `02c_report_fact.sql` | Rejoins both branches into `report_fact`, reshaped into the key-value (EAV) columns the report operator requires |
| 3 | `03_performance_dashboard_report.py` | Final HTML dashboard via `PostgresqlGenerateHtmlTableReport`, reading `report_fact` |

## Dependency chain
```
00_load_website_events
        |
00b_events_contract
        |
01_daily_visit_agg
    /         \\
02_rolling   02b_top_pages
   metrics        |
    \\         /
    02c_report_fact
           |
03_performance_dashboard_report
```
The two parallel branches rejoin at step 2c, whose
`LeastActionCheckIfParentsAreDone` pre-action lists both `02_rolling_metrics.sql` and
`02b_top_pages.sql` in its `parents` array. Step 3 then depends on 2c alone.

## Why step 2c exists
`PostgresqlGenerateHtmlTableReport` hard-codes its own SELECT and requires seven specific
columns (`date`, `dim_key`, `dim_key_grouping`, `dim_value`, `metric_key`, `metric_value`,
`cube_level`). The wide aggregation tables from steps 1/2/2b have none of them, so the report
cannot read them directly — step 2c is the adapter between the two shapes.

## Bundled/required items
Unlike `postgresql-demo-foundations`, this usecase's connections are **not** bundled - they
must be created manually before deploying.

| Item | Name | Purpose | Bundled? |
|---|---|---|---|
| Connection | `leastaction-metrics-s3` | AWS S3 connection (region, aws_access_key_id/secret/session_token) for step 0 | No - create before deploy |
| Connection | `leastaction-metrics-postgres` | PostgreSQL connection (host/port/database/user/password) for steps 0b-3 | No - create before deploy |
| Operator | `S3ToLeastActionPostgres` | Loads gzip NDJSON from S3 into PostgreSQL (draft/unverified - see its publisher_notes) | Must exist in core |
| Operator | `PostgresqlExecuteSQL` | Runs each SQL step (core operator) | Must exist in core |
| Operator | `PostgresqlGenerateHtmlTableReport` | Generates the final HTML report (core operator) | Must exist in core |
| Action | `LeastActionCheckIfParentsAreDone` | Dependency chaining (core action) | Must exist in core |

## Known placeholders — fix before production

1. **JSONB field accessors are guesses.** Steps 1, 2, and 2b read `event_data->>'timestamp'`
   and `event_data->>'page'` from the raw JSONB column landed by step 0. These field names
   are placeholders and MUST be corrected once real S3 event data has been inspected (run
   step 0 once, then `SELECT event_data FROM leastaction_metrics.raw_website_events LIMIT 20`
   to see the actual shape).
2. **The data contract in step 0b is a liveness check only** (`SELECT COUNT(*)` materialized
   into a gate table because `PostgresqlExecuteSQL` rejects top-level SELECT). It does not
   validate row counts, required fields, freshness, or anything schema-specific. Replace with
   real checks - or migrate to `PostgresqlValidatorSQL` - once the schema is confirmed.
3. **The report layout in step 3 is a first pass, not a designed dashboard.** It now reads
   the correctly-shaped `report_fact` table (built by step 2c) and renders three rows: daily
   visits, day-over-day change, and top pages. That is structurally sound and should run, but
   the choice of rows/ordering/formatting has not been confirmed with anyone — adjust
   `metric_template` once stakeholders say what the dashboard should actually show. Also note
   `top_pages` rows are all stamped with `MAX(visit_date)` since that table has no date of its
   own; give step 2b a real date column if per-day page trends are ever needed.
4. **Both connections must be created manually before this usecase can deploy** -
   `leastaction-metrics-s3` and `leastaction-metrics-postgres` are referenced by
   `connection_name` but not bundled with this usecase.

## Template variables
| Variable | Description |
|---|---|
| `{{partition}}` | Task partition key |
| `{{account_laui}}` / `{{project_laui}}` | Resolved at runtime |
| `{{output_parent_laui}}` | Catalog folder LAUI where the HTML dashboard report is published - set at deploy time |

## Deploying
Use the **Usecase Deploy Skill**:
> "deploy usecase leastaction-metrics-pipeline"

Create `leastaction-metrics-s3` and `leastaction-metrics-postgres` connections first, or the
deploy will stop and report them as missing prerequisites.
"""

publisher = "LeastAction"

metadata = {
    "service": "PostgreSQL",
    "category": "Data Engineering",
    "tags": ["leastaction", "metrics", "s3", "postgresql", "pipeline", "dashboard", "aggregation"],
}

version_details = {
    "version": "0.1.0",
    "core": ["0.*"],
}
