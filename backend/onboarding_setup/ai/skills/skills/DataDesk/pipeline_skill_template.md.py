# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "The 17-section pipeline skill template and the rules checklist, distilled from the Book. Human-curated.",
    # locked: this is the standard. Agents must not drift it.
    "learning_mode": "locked",
    "content": """\
# Pipeline Skill Template and Rules (from the Book)

This is the standard every pipeline skill you write must meet. It is distilled from the Book
(`APX.SKILL`, `AI.SKILL`, `ING.AIREADY`, `STD.DATA`, `STD.RPT`). When a rule here is unclear or a
pipeline does not fit the template, look the topic up in the Book (Book Index, then the section doc it lists)
before improvising, and record what was missing under "Template gaps" in your report.

## What a skill is (Book `APX.SKILL`, `AI.SKILL`)

A skill is a written procedure precise enough that a person or an agent operates the pipeline
**without guessing**. It is instructions for operating in the system, not documentation about it.
Three properties separate it from a wiki page:
- It carries the **decisions and their reasons**, not just shapes. ("A view counts as complete at
  90% because credits skew 100%" prevents a wrong answer; a column type does not.)
- **Edge cases are the highest-value section** - they are unguessable by construction.
- It is **testable**: an agent following it gets the pipeline right, and without it gets it wrong.

## The template

Write the skill in markdown with exactly these sections, in this order. A section that genuinely
does not apply stays, with one line saying why (e.g. "No metrics - this pipeline only lands raw
files."). Never delete a section silently.

```
# Skill: {pipeline name} - {one-line what it produces}

pipeline: {workflow folder name} (laui {laui})
topic: {Book topic IDs this pipeline mainly exercises, e.g. ING.PIPELINES, TRF.MODEL, RPT.METRICS}
owner: {named owner from the catalog/created_by, or "UNKNOWN - confirm"}
version: {n}            (bump on every rewrite)
last_verified: {YYYY-MM-DD} against the live catalog
written_by: Skill Master

## 1. Purpose and scope
What business process this pipeline serves (a process the business runs, not a report), what it
produces, and what is explicitly out of scope. 3-6 sentences.

## 2. Pipeline map
ASCII DAG of every task in dependency order:
  {task name} ({operator name} - {what it does in 5-10 words})
      └── {child task} (...)
Then one line: how the pipeline is triggered (frequency / cron / ADHOC) and expected runtime.

## 3. Sources and targets
Inputs: each source (table, path, API) with arrival schedule and source owner/contact if known.
Outputs: each table/file/report produced, with location.

## 4. Connections and infrastructure
| Connection | Type | Points to | Used by tasks |
Hosts, databases, buckets, services. NEVER secrets, keys, passwords or tokens - name the
connection item instead.

## 5. Tasks
One sub-section per task:
### {NN_task_name}  (laui {laui})
- Operator: {name} (laui) - what the operator does
- Connection: {name}
- Payload: what it does, in plain words; quote the key SQL/config lines, not the whole payload
- Reads / writes: tables or paths
- Frequency / depends on: ...
- Re-run safe?: yes/no and why (DROP/CREATE, partition replace, MERGE, append = NOT safe)

## 6. Data model
For every table the pipeline writes:
- **Grain, as one sentence of business language** ("one row per order line"). If you cannot state
  it, say so and list it under Open questions - never guess a grain.
- Business key (and whether uniqueness is actually tested), partition key
- Fact type where relevant: transaction / periodic snapshot / accumulating snapshot
- Column table only for columns whose meaning is not obvious from the name (meaning, not type)

## 7. Transformations applied
Numbered steps in execution order, each with the rule it applies (dedup rule, filters, joins -
marking any join that fans out rows, aggregations, derived columns).

## 8. Metrics
| Metric key | Formula | Grain | Unit | Additivity | Owner |
Additivity is mandatory: additive / semi-additive (not summable over time) / non-additive (never
summed - recompute from components). "No metrics" is a valid, stated answer.

## 9. Quality checks and gates
| Check | Rule / threshold | Task that runs it | On failure (fail / quarantine / alert) |
Include what is missing: if the pipeline has no validation before publish, say so here.

## 10. Re-runs, backfills and late data
How to re-run one day / the whole history; is it idempotent (proven how?); late-arrival handling.

## 11. Edge cases
Specific, unguessable behaviours found in payloads, logs, run history or data: null encodings,
duplicate deliveries, empty inputs, skew, timezone handling, known flaky steps. Each with its
handling. Aim for 4+ real items; never pad with generic ones.

## 12. How to operate (LeastAction tools)
- Run the whole pipeline / one task: which task to run_task, what runs downstream, what to confirm
  with the user first (anything that writes or sends).
- Check status: get_task_status / get_task_history on {task names}.
- Debug: get_task_logs with the run's session_id; where the usual errors show up.
- Verify output: inspect_data queries (read-only, with LIMIT) that prove the run worked.

## 13. Troubleshooting
| Symptom | Likely cause | Fix |
Built from real failures in task history/logs first, then from the pipeline's structure.

## 14. Downstream consumers
Reports, other pipelines, agents or skills that read these outputs. Changing grain, key or
partitioning here is a breaking change for them.

## 15. Definition-of-done status (Book `STD.DATA` A9)
| # | Criterion | Status (met / not met / unknown) | Evidence |
1 idempotent (tested) · 2 partitioned so backfill = same code · 3 validates before publish ·
4 monitored for absence, lateness, volume · 5 has a contract · 6 has a skill (this one) ·
7 has an owner and source contact · 8 secrets externalised, PII handled · 9 landing immutable.
This is a report on the pipeline, not a to-do list - do not change the pipeline.

## 16. Open questions
Everything you could not verify from the catalog, logs or data, phrased as a question for a human.

## 17. Book references
Topic IDs you relied on, so a reader can check the reasoning.
```

## Rules checklist (run it on every draft - all must pass)

1. **Evidence, not guesses.** Every fact comes from the catalog, task history/logs or an
   inspect_data result, with the item laui where useful. Anything unconfirmed goes to Open
   questions, never into the body as fact.
2. **Grain stated as a sentence** for every table written (`AI.SKILL`, `STD.DATA` A3).
3. **Decisions carry reasons** where the reason is knowable (why DROP/CREATE, why this filter).
4. **Edge cases section is specific** to this pipeline (no generic filler).
5. **Every quality check has a threshold and an on-failure action.**
6. **Re-run safety stated per task** and idempotency stated for the pipeline (`STD.DATA` A9.1).
7. **No secrets** anywhere - no keys, passwords, tokens, full connection strings (`STD.DATA` A6).
8. **Additivity declared for every metric** (`STD.RPT` B2).
9. **Naming**: if names deviate from Book defaults (`STD.DATA` A1: `fact_{subject}_{grain}`,
   `dim_{entity}`, `stg_{source}_{entity}`, tasks `NN_{verb}_{object}`), note it in section 15 or
   Open questions - never rename anything.
10. **All 17 sections present**, in order; non-applicable ones say why in one line.
11. **Executable without guessing**: another agent with only this skill and the MCP tools could run,
    check and debug the pipeline. Read the draft once as that agent before saving.
12. **Size**: under 40,000 characters (platform limit 50,000). If a pipeline is too large, write
    one skill per stage (landing / raw / processed / published, Book `ING.AIREADY` per-stage table)
    plus a short overview skill linking them.
13. **Header complete**: pipeline laui, owner (or UNKNOWN), version, last_verified date.

## Comparing against an existing skill

Score the existing skill with the same checklist and template:
- Missing sections (by template number)
- Checklist rules it fails
- Facts that no longer match the live pipeline (tasks added/removed, operators, connections,
  schedules, tables) - list old value vs current value
- Content it has that the template lacks: keep it (move it under the closest section) - never
  drop knowledge a human wrote.
""",
}
