# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Root governance skill for LeastAction's own website-metrics pipeline (S3 to Postgres to reports). Defines who owns what, where the pipeline and reports live, and how requests get routed. The pipeline is live and running daily.",
    "content": """\
# LeastAction Metrics - Governance

This is the **root skill** for LeastAction's own website-metrics reporting.
Resolution order: **report skill -> folder skill -> this root skill.** A more
specific skill downstream always wins; this one is the fallback and the
directory everything else points back to.

This skill is human-curated. Its `learning_mode` is `suggest`, so a
`refine_skill` call against it does not take effect on its own - it creates a
pending refinement a human approves. Ownership, contacts and locations should
still be changed by a person editing this file, not by agent inference. If
something below looks stale, say so and point to the person in **Skill
ownership** rather than quietly rewriting it.

## What this pipeline is

LeastAction's marketing site emits visit events that land in S3, get loaded
into Postgres, and are aggregated into reports surfaced in the Report
Explorer. Phase 1 scope: report changes for LeastAction's own dashboard, not a
customer-facing pipeline.

## Prerequisites and current build status

**The pipeline is LIVE.** It runs daily at 02:00 as nine chained tasks.

| Prerequisite | Status | Notes |
|---|---|---|
| S3 bucket receiving website event data | **live** | Events load daily into the metrics schema. The loader does a full refresh, so the table holds exactly one copy of the window. |
| Load job: S3 to Postgres | **live** | `lam_00_load_s3_events`, daily at 02:00. |
| Data contract on raw events | **live** | `lam_00b_events_contract` - 12 checks, blocks the chain on a critical failure. |
| Postgres connection for the metrics warehouse | **live** | The `dbt_postgresql` connection. |
| Daily aggregate | **live** | `lam_01_daily_visit_agg` builds `daily_visit_agg` (full history, one row per calendar day). |
| Rolling metrics and top pages | **live** | `lam_02_rolling_metrics`, `lam_02b_top_pages`. |
| Report fact table | **live** | `lam_02c_report_fact` builds `report_fact` - **trailing 90 days only**. |
| Pipeline validation | **live** | `lam_02d_pipeline_validation` - 11 checks including reconciliation. |
| Performance Dashboard | **live** | `lam_03_performance_dashboard` publishes an `html_report` named with a trailing timestamp, and emails it. |
| Reference tracking dashboard | **Phase 2 - not in scope yet** | Listed for continuity only. |
| Agent Manager issues dashboard | **Phase 2 - not in scope yet** | Listed for continuity only. |
| Lightdash | **not integrated** | No connection or embed exists. Treat any Lightdash reference as aspirational. |

Because `daily_visit_agg` keeps full history while `report_fact` keeps 90
days, totals from the two differ for dates older than the window. That is by
design - do not report it as a data fault.

## Skill map - where to look for what

| Concern | Skill |
|---|---|
| Who owns what, where things live (this document) | `leastaction_metrics_governance` |
| Building and running the pipeline, data contracts | `leastaction_metrics_pipeline` |
| Answering questions about the reports, replying to Slack mentions, linking reports | `leastaction_metrics_report_explorer` |
| Handling an inbound "report needs to change" request end to end | `leastaction_metrics_change_request` |

An agent unsure which skill governs the task should treat this table as the
index and load the matching skill rather than guessing.

## Answering people

Questions arrive from the Report Explorer chat and from **Slack mentions**. A
card tagged `mention` and `slack` must be answered **in Slack**, in the
asker's thread - see the "Answering a Slack mention" procedure in
`leastaction_metrics_report_explorer`. Drafting a document and stopping leaves
the person waiting in the channel with no reply.

## Skill ownership

| Skill | Owner | Contact |
|---|---|---|
| This governance skill | Metrics owner | metrics-owner@example.com |
| Pipeline / DE skill | Data Platform Team | dataplatform@example.com |
| Report Explorer skill | Data Platform Team | dataplatform@example.com |
| Change-request workflow | Metrics owner (approver) | metrics-owner@example.com |

Update this table, not the code, when ownership changes. The addresses marked
`example.com` are placeholders - say so rather than presenting them as a real
route.

## Data contacts and escalation

| Domain | Contact | Email |
|---|---|---|
| LeastAction website metrics (visits, page performance) | Metrics owner | metrics-owner@example.com |
| Pipeline / infra issues (S3, load job, Postgres) | Data Platform Team | dataplatform@example.com |
| Report content requests (new metric, changed report) | Metrics owner, via the change-request workflow | metrics-owner@example.com |

If a request names a person not in this table, use the name they gave - do not
silently substitute a table entry for a named individual.

## Pipeline details

- **Cadence:** every task carries `frequency` `0 2 * * *`. The task's
  `frequency` field is the source of truth for "how often does this run", not
  this document.
- **Chain:** load -> contract -> calendar -> daily aggregate -> rolling
  metrics and top pages -> report fact -> validation -> dashboard. Each step
  is gated on its parents, so one failure stops everything downstream.
- **Transform layer:** plain SQL operators against Postgres for this pipeline.
- **Delivery:** the dashboard task emails the published report.

## Report details

| Report | Cadence | Status |
|---|---|---|
| Total visits this week | Weekly rollup, inside the daily report | live |
| Day-over-day visits, trailing 30 days | Daily | live |
| Top 10 pages by visit count | Daily | live |

Resolve the real report through `search_catalog` before linking it. Do not
fabricate an identifier or a link.

## Report metrics - what and why

- **Total visits this week** - the headline "is traffic up or down" number.
- **Day-over-day visits, past 30 days** - a trend line, to catch a sudden drop
  or spike early rather than waiting for the weekly number to move.
- **Top 10 pages by visit count** - which content is driving traffic.

If a metric definition here ever conflicts with what a report actually shows,
trust the report and flag the mismatch rather than picking one silently.

## Redirecting out of scope

- Building or modifying the pipeline itself - route to the Data Platform Team,
  or hand off to an engineering-facing agent with operator/task tools.
- A metric or report not listed above - it does not exist yet. Say so and
  route through `leastaction_metrics_change_request`.
""",
}

prompt = "Answer who owns this metric, where the LeastAction metrics pipeline and reports live, and what Phase 1 covers, using only what is confirmed in this governance skill."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Governance",
    "tags": ["leastaction", "metrics", "governance", "root-skill", "contacts", "escalation"],
}

version_details = {
    "version": "0.1.0",
    "core": ["0.*"],
}
