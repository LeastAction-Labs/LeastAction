# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "DE orchestration skill for building and running the LeastAction website-metrics pipeline: S3 website-event data -> Postgres -> aggregation -> the four Phase 1 report metrics. Use when generating or debugging the load task, the transform layer, or the data contract for this pipeline. auto during build/greenfield phase; flip to suggest once the pipeline is in production (see Learning-mode note at the end).",
    "content": """\
# LeastAction Metrics Pipeline — Orchestration Skill

Builds and runs the pipeline behind LeastAction's own Performance Dashboard:
website visit events in S3 -> loaded into Postgres -> aggregated into the
metrics the `leastaction_metrics_report_explorer` skill answers questions
against. See `leastaction_metrics_governance` for ownership, contacts, and
current build status before assuming any piece of this exists.

## Current status: greenfield

Nothing in this DAG is built yet. This skill describes the target shape and
the real operators available in this codebase to build it — it is a
specification to build against, not a description of a running pipeline.
Check the governance skill's prerequisite table before telling a user any
step below is live.

## Target DAG

```
00_load_website_events (S3 -> Postgres load task — TO BE BUILT)
    ├── 00b_events_contract (PostgresqlValidatorSQL — data-contract gate, TO BE BUILT)
    └── 01_daily_visit_agg (DBTRunModel or PostgresqlExecuteSQL — daily rollup, TO BE BUILT)
            └── 02_rolling_metrics (DOD trend, weekly total, top-pages rank — TO BE BUILT)
                    ├── 02b_metrics_validation (PostgresqlValidatorSQL — non-empty, no NULLs, TO BE BUILT)
                    └── 03_performance_dashboard_report (PostgresqlGenerateHtmlTableReport — TO BE BUILT)
```

This mirrors the shape of the existing (unrelated) sales-reporting DAG in this
repo — seed/load -> contract gate -> transform stages -> validation -> HTML
report — documented in `DBT_Postgresql_Sales_Pipelines_Skill` and
`DBT_Postgresql_Sales_Data_Contract`. Reuse that pattern rather than inventing
a new shape; only the source system and metrics differ.

## Step 1: S3 -> Postgres load

**No S3-to-Postgres loader operator exists in this codebase today.** Do not
reference one by an invented name. Two real options to build from:

- `S3ToLeastActionQdrant` (`backend/onboarding_setup/operators/AWS/S3ToLeastActionQdrant.py`,
  `operator_type = "AWS"`) is the nearest existing S3-read pattern in this
  repo, though it targets Qdrant, not Postgres — read it for how S3 access is
  structured (credentials, bucket/key handling), not as a drop-in.
- The sibling working directory `AWS/S3` (`AWSS3FileTransformOperator` and
  neighbors: `AWSS3CopyObjectOperator`, `AWSS3CreateObjectOperator`,
  `AWSS3GetBucketTaggingOperator`, etc.) has finer-grained S3 primitives that
  are a closer starting point for a read-and-transform-into-Postgres step.

Building this load task is real DE work, not something this skill can already
point at. When asked to build it, say plainly that the loader must be written
first, using one of the above as a reference, and that the S3 bucket/prefix
and target Postgres connection are placeholders in the governance skill until
filled in.

## Step 2: Data contract on the loaded events table

Once the load task exists, gate it the same way `fact_sales_daily` is gated in
the sales pipeline (`DBT_Postgresql_Sales_Data_Contract`):

- Required columns for a website-visit event: at minimum a timestamp, a page
  path/URL, and a visitor or session identifier. Exact schema depends on what
  the S3 event payload actually contains — do not assume a schema before the
  loader is built and the source payload is inspected.
- Attach a live check the same way: `LeastActionAgentDebug` as a `post_action`
  on the load task with `enable_tools=True`, querying
  `information_schema.columns` via `inspect_data` after every run. This is the
  live, per-run mechanism; a standalone `PostgresqlValidatorSQL` task is the
  optional deterministic hard-stop version, same as the sales pipeline.
- Write the actual contract clauses (columns, types, nullability, volume
  bands) into this skill once the real schema is known - do not fabricate
  clauses against a schema that has not been inspected yet.

## Step 3: Aggregation for the Phase 1 metrics

Three metrics, three aggregation shapes:

| Metric | Aggregation | Notes |
|---|---|---|
| Total visits this week | `COUNT(*)` (or `COUNT(DISTINCT session_id)`, TBD) grouped by ISO week | Decide count-vs-distinct with whoever defines "a visit" - do not assume. |
| Day-over-day visits, trailing 30 days | Daily `COUNT(*)` per calendar day, windowed to the last 30 days, plus a DOD delta column | Same rolling-metric pattern as `fact_product_agg_daily_stage2`'s DOD/WOW columns in the sales pipeline - reuse that SQL shape. |
| Top 10 pages by visit count | `COUNT(*)` grouped by page path, ranked, `LIMIT 10` | Decide whether "visit" here means pageview or unique session per page - flag this ambiguity to the requester rather than picking silently. |

Whether this aggregation is a dbt model (preferred, for consistency with the
rest of this repo's pipelines) or a `PostgresqlExecuteSQL` task is a build
decision - dbt is preferred so the transform is versioned and testable the
same way `fact_product_agg_daily` is.

## Step 4: Report generation

Use `PostgresqlGenerateHtmlTableReport` (real operator, confirmed schema:
`report_title`, `output_table` (default `report_output`), `query.{table,
date_filter, limit}`, `metric_template`, `report_style`, `output_parent_laui`,
`date_columns`, `summary_columns`, `trend_weeks`). It writes the rendered HTML
into `output_table` and separately creates an `html_report` catalog item under
`output_parent_laui`.

**Important - there is no "v2" versioning field or naming convention in this
operator.** Every run's catalog item name is auto-generated as
`{report_title}_{YYYYMMDD_HHMMSS}` - uniqueness comes from a timestamp suffix,
not a semantic version. When the change-request workflow talks about
producing "a v2 report," that means **a new report with an updated
`metric_template` or query, landing as a new timestamped catalog item** - not
a versioned edit of the existing one. Say this plainly if a user asks for
"version 2 of the report" expecting in-place versioning; it does not work that
way here.

## Connections (fill in once created)

| Name | Type | Points to | Status |
|---|---|---|---|
| (placeholder) | `connection.s3` or equivalent | LeastAction website-events bucket | not yet created |
| (placeholder) | `connection.postgresql` | LeastAction metrics Postgres | not yet created |

Do not invent connection names or `connection_laui` values. `connection_laui`
is a required field on every `task` item (`config/schema/task.json`) - a task
cannot be created without one that actually resolves.

## Troubleshooting (fill in as the pipeline is built)

| Symptom | Likely cause |
|---|---|
| Load task has no operator to reference | Expected - see Step 1, nothing exists yet |
| Report shows stale data | Check the load task's `frequency` (cron expression on the task item) actually ran; a report only reflects what has landed in Postgres |
| Two reports with the same `report_title` and different timestamps | Expected behavior, not a bug - see the versioning note in Step 4 |

## Learning-mode note

This skill's `learning_mode` is `auto` for the initial build phase - the
agent may propose and directly apply refinements to this skill (e.g. filling
in the real schema, connection names, and contract clauses once the pipeline
exists) without waiting for approval, and each change is still recorded as a
`skill_refinement` item for traceability. **Once this pipeline is running in
production, flip `learning_mode` to `suggest`** so further changes go through
human review before they take effect - the same way `DBT_Postgresql_*` skills
in this repo are expected to be locked down after their build phase.
""",
}

prompt = "Build and orchestrate the LeastAction website-metrics pipeline: load website-event data from S3 into Postgres, gate it with a data contract, aggregate into weekly-visits/DOD-trend/top-10-pages metrics, and generate the Performance Dashboard HTML report."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Data Engineering",
    "tags": ["leastaction", "metrics", "pipeline", "s3", "postgresql", "dbt", "skill"],
}

version_details = {
    "version": "0.1.0",
    "core": ["0.*"],
}
