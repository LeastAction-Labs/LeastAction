# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Installer context for Data Desk agents: the warehouse, zones, storage layout, orchestration and the pipelines that already exist. Edit it for your stack.",
    # suggest: the installer edits this directly; an agent's proposed changes need a person's approval.
    "learning_mode": "suggest",
    "content": """\
# Infra and Stack

What every pipeline on this workspace inherits. Edit it for your stack: an agent reads this instead of
guessing. Anything still marked `UNFILLED` is a question the agent asks before it designs against it.

## Warehouse and engine
- The bundled demo database: PostgreSQL (`postgres_demo_db`, reached through the `Postgresql` connection).
- Your warehouse: UNFILLED - name it, its engine, and which connection item reaches it.

## Zones and storage layout
- Land raw, refine forward. The zone names and where each lives (schemas, buckets, prefixes): UNFILLED.
- Object storage for landed files (bucket and prefix layout, file formats): UNFILLED.

## Orchestration
- LeastAction tasks in workflow folders, chained with `LeastActionCheckIfParentsAreDone` pre-actions.
- Transformations: SQL with `PostgresqlExecuteSQL`; dbt models through the `DbtServer` connection and the
  DBT operators (`DBTRunModel`, `DBTRunSelectModel`).
- Validation: `PostgresqlValidatorSQL` (checks only, it does not transform). Reports:
  `PostgresqlGenerateHtmlReport` and `PostgresqlGenerateHtmlTableReport`.
- Loading files: there is no typed CSV loader. `S3ToLeastActionPostgres` lands gzip NDJSON events into a
  single JSONB column, so a CSV feed needs a loader proposed as a step.

## What already exists
- `postgresql_demo` - a three-task demo workflow.
- `dbt_sales_reporting` - the sales reporting pipeline (`00_fact_sales_daily` and its aggregates).
- Your existing pipelines and the neighbouring contracts a new dataset should reference: UNFILLED.

## Sizing and increments
- Expected volumes, retention, and whether loads are full or incremental by default: UNFILLED.
""",
}
