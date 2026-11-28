# Skill Master and the Book

**Skill Master** onboards new source data. Point it at a source ("a team drops order files in this bucket every day, propose the end result") and it proposes everything needed to reach a published report: ingestion, model, pipeline, validations, alarms, a data-quality dashboard and the reports. It proposes all of it as one design document that you approve one step at a time. Nothing is created or run until its step is approved.

The work is done for a **target agent**, the agent that will own the pipeline. On the Data Desk team that is **Data Engineer**. As the last step, Skill Master writes Data Engineer's skills for the new pipeline, and they wait for your approval too.

The design document is a deliverable, not scaffolding. It records why the pipeline is shaped the way it is (why this grain, why this exclusion, what is monitored), in a form someone can read in six months.

For the Agent View itself (chats, plan mode, approvals), see [Data Desk](/path?laui=getting-started-06-ai-07-data-desk&itemtype=doc.file&itemname=Data%20Desk).

---

## 1. Fill in Data Engineer's context skills first

A new agent has low knowledge of your workspace, not low skill. It does not know your stack, your conventions or your fiscal calendar. Data Engineer carries four context skills, shipped as templates with `UNFILLED` markers:

| Skill | What you fill in |
|---|---|
| **Infra and Stack** | The warehouse and engine, zones and storage layout, orchestration, what already exists, sizing and increments |
| **Connections and Access** | Which connection item points where, and what each one may be used for |
| **Naming and Conventions** | Schemas, table and task naming, partitioning, any deviations from the Book's standard |
| **Domain and Measures** | Fiscal calendar, business timezone, close and restatement rules, revenue recognition, the metric registry |

Edit them under **Skills** for Data Engineer, or in the developer view. Skill Master reads all four before it designs anything. When a design depends on a field that is still `UNFILLED`, it asks you rather than inventing a convention: a design built on an invented one looks finished and is wrong.

These skills are yours. Upgrading LeastAction re-runs setup but does not overwrite them.

---

## 2. Ask for a design

Select **Skill Master**, turn on **Plan** in the message box, and describe the source and what you want from it. Name the depth if you want something other than Standard:

| Depth | What it does | Tool calls, at most |
|---|---|---|
| Quick | Reads the catalog and the Book only, no data | 25 |
| Standard (default) | Also profiles the main tables or files and proves the grain | 45 |
| Deep | Also hunts anomalies, samples many files, checks drift across files | 80 |

For example:

> Orders land daily as CSV under `s3://example-bucket/orders/` (AWS connection `aws_demo`). Propose the end result: daily and monthly revenue by region. Standard depth.

Skill Master then:

1. **Classifies the request.** New data on a platform the team already runs (the common case), everything new, or a change to existing data.
2. **Finds what exists.** The operators, workflows and connections already in the catalog, then the marketplace. It fits the team's tooling and never brings a second orchestrator. A missing operator is a proposal in the design, not a blocker.
3. **Profiles the source in place, read-only**, with `inspect_data`: row and distinct counts, null rates, ranges, inferred types, rejected rows. Files in object storage are read where they sit.
4. **Proves the grain.** It runs the uniqueness test and puts the query and result in the document.
5. **Writes the design document** in a card in the team's Inbox.

---

## 3. Review the design

The document opens with plain sections:

- **Context:** the request, its classification, the target agent, the depth, the conventions inherited.
- **Source:** the profile, with its evidence and the rejected rows.
- **Flow:** a diagram from landing to published, with every validation gate and every alarm drawn where it fires.
- **Mock report:** what the finished report will show, with representative numbers, labelled MOCK.
- **Not doing** and **Open questions.**

Then one `Step N` per part to approve, in build order. The usual steps:

1. **Ingest:** the loader and the data contract, with the uniqueness proof.
2. **Model and pipeline:** tables, grain, keys and stages, and the tasks with their dependency chain.
3. **Validations and alarms:** each gate with its threshold and what happens on failure; alarms for absence, lateness, volume, quality and cost, including the check that fires when nothing arrived.
4. **Data-quality dashboard** over the checks now running.
5. **Metrics and reports:** the definitions, then the report.
6. **Skills for Data Engineer:** the skills for each stage and, last, the pipeline skill, written against what actually ran.

Each step says exactly what will be created and run and how it will be verified. If a step is wrong, use **Reject with feedback** on it; Skill Master revises the document and you review the new revision.

---

## 4. Approve a step

**Approve & run** commissions all the work for that step, not just a create:

| Phase | What Skill Master does |
|---|---|
| Create | The tasks and items the step names, in the team's framework, with their dependencies |
| Run | Explicitly, in order |
| Validate | Checks that the gates designed for this step fire, and that the blocking ones block |
| Verify | The silent checks: rows in equal rows out, types are the declared ones, the dedup key deduped, the right partition was replaced |
| Reconcile | Against the contract's own numbers |
| Report | Marks the step done or failed, with the items, tables, row counts, checks passed and failed, and anything it could not check |

A failure is reported as failed, never as done. Between steps you can ask Data Engineer, or another agent, to look at what landed before you approve the next one.

The skills step proposes each skill for Data Engineer. They appear in **Agent actions** as "Create skill …". Approve one and it becomes Data Engineer's skill; decline it and nothing is created. Skill Master never overwrites an existing skill: a change to one goes through a refinement you approve under **Skills**.

---

## 5. The Book

Skill Master designs against the **LeastAction Full-Stack Data Engineering Book**, the standard for how LeastAction pipelines are built. It cites the Book's topic IDs (for example `ING.AIREADY`, `TMP.CONTRACT`) in what it writes.

Setup imports the Book into the Data Desk team's `Knowledge` folder: one document per section, a **Book Index** that lists every section, and **The Book (search)** index for topics Skill Master cannot place from the index.

### What ships

**Chapter 14, the AI templates,** ships with LeastAction. These are the templates Skill Master fills in: `TMP.TOOLING`, `TMP.SOURCE`, `TMP.CONTRACT`, `TMP.MODEL`, `TMP.DEFINITION`, `TMP.OPS`, `TMP.DIAGRAM`, `TMP.PIPELINE`, `TMP.RULES` and `TMP.PROPOSAL`. With only Chapter 14 installed, Skill Master works as described here, but the topics the templates cite from other chapters are missing. It says so once in the document and lists what they would have decided under **Open questions**.

### Getting the full Book

Chapters 1 to 13 are private. [Ask LeastAction Labs for access](https://leastactionlabs.com/contact), then give setup one of these in `.env`:

```bash
# A GitHub token that can read the Book repository
BOOK_GITHUB_TOKEN=github_pat_...
# BOOK_REPO_URL=https://github.com/LeastAction-Labs/LeastAction-FSDE-Book   # the default

# or a local checkout (mounted into setup; default ./book, which git ignores)
BOOK_DIR=/path/to/LeastAction-FSDE-Book
```

Then re-run setup:

```bash
docker compose run --rm setup-helper
```

The import replaces the Chapter 14-only index with the full one. Setup never prints the token.

### Copyright

The Book is © LeastAction Labs, Inc., all rights reserved. It is not covered by LeastAction's licences. You may use it inside a LeastAction install; do not copy, republish or redistribute it outside LeastAction without written permission from LeastAction Labs. Every imported section carries this notice. See `backend/onboarding_setup/ai/book/NOTICE.md`.

---

## Rules Skill Master follows

- **Evidence, not guesses.** Every fact comes from the catalog, the logs or an `inspect_data` result. Anything unconfirmed is an open question.
- **Read anything, change nothing outside an approved step.** Reading is always allowed; creating, running and resetting are not.
- **No secrets in documents or skills.** It names the connection item instead of copying a key or connection string.
- **Budget.** It stays within the depth's tool-call budget. When the budget runs out, it writes the document with what it has and lists what it did not check.

The model is set on the `ClaudeApi` connection. A stronger model writes noticeably better designs; Skill Master's limits (40 turns, 90 tool calls, $5 a thread) are set on the agent.

---

## Related

- [Data Desk](/path?laui=getting-started-06-ai-07-data-desk&itemtype=doc.file&itemname=Data%20Desk) — the Agent View, approvals and connectors
- [Data Desk troubleshooting](/path?laui=getting-started-06-ai-09-data-desk-troubleshooting&itemtype=doc.file&itemname=Data%20Desk%20Troubleshooting)
- [Data Inspector](/path?laui=getting-started-10-reference-api-12-query&itemtype=doc.file&itemname=Query) — `inspect_data`, which Skill Master profiles with
