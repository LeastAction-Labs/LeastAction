---
chapter: 14
domain: TMP
title: AI Template
topics: [TMP.OVERVIEW, TMP.SOURCE, TMP.CONTRACT, TMP.MODEL, TMP.DEFINITION, TMP.OPS, TMP.DIAGRAM, TMP.TOOLING, TMP.PIPELINE, TMP.RULES, TMP.PROPOSAL]
status: written
---

# Chapter 14 — AI Template

> **Reference chapter — fork this one.** Vendor-neutral and built to last, but like
> [Chapter 13](13%20STD%20%23%20Standards.md) this chapter is meant to be **copied into your
> repository and edited** until it describes your organisation. Unfamiliar term? See the
> [Glossary](GLOSSARY.md).

**In one screen.** [Chapter 03](03%20ING%20%23%20Ingestion.md) (`ING.AIREADY`) says a dataset is
AI-ready at four stages, and that each stage is captured as a written skill.
[Chapter 11](11%20APX%20%23%20Worked%20artifacts.md) shows those artifacts **filled in**. This
chapter holds the **blank forms** and the rules for filling them — the thing you actually hand an
agent. There are eight: four stage templates (source, contract, model, definition), three that cut
across all of them (operations and alarms, the flow diagram, the tooling already in use), and the
pipeline skill, written **last**, once a pipeline exists to describe. The single idea to carry
out: *a template is not a document outline, it is a refusal to accept a guess* — every field is
either evidence or an open question, and the fields most likely to be guessed (grain, business
key, additivity) are the ones that demand a test result rather than a sentence.

*~25 min read · fork and fill in ~1 h with the team*

## How to use this chapter

`TMP.OVERVIEW`

**These templates are the source of truth.** Wherever your platform holds an operating copy — a
skill item attached to an agent, a file in a repo, a wiki page — that copy is a **projection** of
the template here. Edit the chapter; re-project. A fix made only to the live copy is lost the next
time anything re-seeds, and a template that drifts from its projections stops being a standard.

**Four stages, four templates, plus one.** From `ING.AIREADY`:

| Stage | AI-ready means | Template | Written when | Approved by |
|---|---|---|---|---|
| Landing | sample rows, source owner + contact, arrival schedule, format quirks | `TMP.SOURCE` | first contact with the source | data lead |
| Raw | schema and types, grain, business key, dedup rule, load semantics | `TMP.CONTRACT` | after profiling, **before** any loader is written | data lead |
| Processed | the model, relationships, join paths, cardinality | `TMP.MODEL` | before the transformation is built | data lead |
| Published | metric definitions and ownership | `TMP.DEFINITION` | before the first report ships | BI lead + business owner |
| *all* | what is monitored, what pages whom, the freshness promise | `TMP.OPS` | **at design time**, not after the first incident | data lead + on-call |
| *all* | the flow, with every validation gate on it | `TMP.DIAGRAM` | with the design; it is what the reviewer reads first | data lead |
| *all* | the frameworks already in use that this must extend | `TMP.TOOLING` | **first**, before proposing anything | data lead |
| — | how to operate the thing that now exists | `TMP.PIPELINE` | **last**, once the pipeline runs | data lead |

The ordering is the point. A pipeline skill written first describes a pipeline nobody has built,
which makes it fiction that reads like documentation. The first four are *design* artifacts and
can precede the code; the fifth is an *operating* artifact and cannot.

**Which ones you need depends on what is new** — the steady-state classification from
`ING.AIREADY`:

| What is new | Source | Contract | Model | Definition | Ops | Diagram | Tooling | Pipeline |
|---|---|---|---|---|---|---|---|---|
| New everything | new | new | new | new | new | new | new | new |
| **New data** (new dataset, platform you already run) | new | **new** | extend existing | extend existing | new | new | **inherit** | **new** |
| Change to existing data | — | version it | version it | version it | revisit thresholds | update it | inherit | version it |

`TMP.TOOLING` is the one that is almost never new — that is the point of it. The middle row's
`inherit` is what stops a second orchestrator appearing.

The middle row is the common case, and getting it wrong is how a warehouse ends up with fifteen
ingestion styles. A new dataset earns a new contract and a new pipeline skill. It **inherits**
conventions, infrastructure and neighbouring models — it does not re-derive them.

### Notations are named; implementations get a slot

One rule governs this chapter, and the line it draws is not "never be concrete" — it is between a
**notation** and an **implementation**.

A notation is a durable way of *writing something down*. SQL, Markdown, cron expressions, object
paths, Mermaid flowchart syntax: these outlive their renderers and readers, they diff as text, and
the Book names them freely because naming them costs nothing in ten years' time.

An implementation is a product that currently *fills a role*. An orchestrator, a SQL
transformation framework, a test framework, a BI tool, a warehouse. These get a **slot**, never a
name — the templates say `{scheduler}`, `{test framework}`, `{BI tool}`.

The reason is that the two age at completely different rates. *"Validate before you publish, with
a threshold and an on-failure action"* has been true for decades and will outlast every tool that
currently implements it. *"Write a suite in this quarter's test framework"* is a practice with a
window — the obvious answer today, a migration in two years, possibly unnecessary the day an agent
generates the checks directly. A standard that names the implementation ages into a standard that
is **wrong**, and a reader cannot tell which parts of a stale standard are still true. That is
worse than a standard that says less.

So the division of labour is deliberate:

| | Names an implementation? | Changes when |
|---|---|---|
| The Book — this chapter included | **never** (notations, yes) | the *process* is better understood |
| `TMP.TOOLING`, filled in | **always** — that is its entire job | your stack changes |
| Every other filled artifact | only by reference to `TMP.TOOLING` | the pipeline changes |

This is why `TMP.TOOLING` exists as a separate template rather than as a section inside the
others: it quarantines the volatile part. When the stack changes, one artifact is rewritten and
the rest still describe what is true.

### The filling contract

Every template in this chapter is filled under the same four rules. They are repeated in
`TMP.RULES` as a checklist, but they are not optional anywhere:

1. **Evidence or Open question — never a guess.** A field you cannot support with a query result,
   a catalog fact, a log line or a named human goes to *Open questions*, phrased as a question.
   A plausible sentence in the body is worse than a blank, because it looks finished.
2. **Proofs, not assertions, for the three dangerous fields.** Grain, business key and additivity
   are the fields an agent will confidently get wrong, and each one propagates. Each must carry
   the query and its result, not a claim.
3. **Name the connection, never the secret.** No keys, passwords, tokens or full connection
   strings in any artifact. Reference the connection by its catalog name.
4. **Inherit before you invent.** If a convention exists in [Chapter 13](13%20STD%20%23%20Standards.md),
   cite it. Deviation is allowed and is recorded as a deviation, with its reason.

### Who fills these in

Either a person or an agent may draft any of these. The difference is only in the approval gate,
and the gate exists because of rule 2: *a grain inferred from one sample can be confidently wrong,
and a wrong grain approved into a skill now propagates automatically*. See `TMP.PROPOSAL` for the
envelope a drafted artifact travels in and what approval actually means.

---

## TMP.SOURCE — the source skill

`TMP.SOURCE`

**Stage: Landing. Written on first contact with a source, before anything is loaded.** This is the
artifact teams skip, and skipping it is why the same questions get re-asked every quarter: who
owns this feed, when does it arrive, what does a bad day look like.

```
# Source: {source name} - {what it emits, in business terms}

topic: ING.SOURCES
owner: {the team that produces it}
contact: {named human or rota, and how to reach them}
version: {n}
last_verified: {YYYY-MM-DD}
written_by: {person or agent}

## 1. What this source is
The business process that emits this data, in 2-4 sentences. Not the file format - the process.
("Every completed checkout writes one row" is a source description. "A daily CSV" is not.)

## 2. Where it lands
Connection: {connection item name} - never credentials, never a full connection string.
Path or prefix pattern: {s3://bucket/prefix/dt=YYYY-MM-DD/...}, with the variable parts named.
Retention at the landing zone, and whether landing is immutable.

## 3. Arrival
Schedule: {expected cadence and clock time, with timezone}.
Expected volume: {rows or bytes per delivery, and the normal range}.
Lateness: how late is normal, how late is an incident.
Absence: what a missing delivery looks like, and whether anything currently detects it.

## 4. Format and quirks
Format, encoding, compression, delimiter and quoting.
Header behaviour: present / absent / sometimes, and whether header names are trustworthy.
Null encoding: the literal strings that mean null in this feed ("", "NULL", "\\N", "-", "0000-00-00").
Date and timestamp formats, and the timezone each one is in.
Type drift seen so far: a column that arrives as a number in some files and a string in others.
Anything that would break a naive parse.

## 5. How this profile was produced
The exact read used to sample it, so the next person can repeat it:
  SELECT * FROM read_csv('{path}', ignore_errors=true, store_rejects=true) LIMIT {n}
and the sample's extent: how many files, which dates, how many rows.

## 6. Profile - evidence
| Column | Inferred type | Rows | Distinct | Null rate | Min | Max | Notes |
Types inferred from the VALUES, not the headers. Headers lie, values do not.
If the sample is one file, say so here - a single-file profile is a hypothesis, not a fact.

## 7. Known anomalies
Completeness, referential integrity, temporal oddities, duplicate deliveries, skew,
business-logic boundaries, schema drift. Each with how often it occurs and what it breaks.
"None found in a sample of N rows across D days" is a valid, stated answer.

## 8. Access and sensitivity
Who may read this. Columns carrying personal or restricted data, and the handling they require.
Anything that must not leave the landing zone unmasked.

## 9. Open questions
Everything above that could not be verified, as questions for a named human.

## 10. References
Book topics relied on; neighbouring sources this one resembles.
```

**Rules specific to this template**

- **Profile before you describe.** Sections 6 and 7 are produced by running queries, not by reading
  a schema someone sent you. If no sample is reachable, the artifact stops at section 5 and says so.
- **Headers lie, values do not.** Inferred types come from the data. Where header and values
  disagree, record both and flag it in section 7.
- **A one-file sample is a hypothesis.** Say the extent of the sample in section 6. Most
  schema-drift bugs are invisible in a single file.
- **Absence is a finding.** If nothing monitors for a missing delivery, section 3 says that
  outright. It is the most common unmonitored failure in ingestion.

---

## TMP.CONTRACT — the contract skill

`TMP.CONTRACT`

**Stage: Raw. Written after profiling and before the loader.** The contract states what must be
true for data to be accepted. It is the only artifact here with teeth at runtime: every rule in
section 6 should correspond to a check the pipeline actually runs.

A filled example lives at `APX.CONTRACT` in [Chapter 11](11%20APX%20%23%20Worked%20artifacts.md).

```
# Contract: {dataset name}

topic: ING.CONTRACTS
source: {the TMP.SOURCE artifact this consumes}
owner: {accountable human}
version: {n}            (bump on any breaking change; see section 9)
last_verified: {YYYY-MM-DD}
written_by: {person or agent}

## 1. Grain - one sentence of business language
"One row per {thing} per {period or qualifier}."
If you cannot write this sentence, STOP. Do not proceed to section 2. Record it as the first
open question and get a human. A wrong grain approved here propagates into every artifact after it.

## 2. Business key - and the proof
Key columns: {col, col, ...}
Uniqueness test, with the query and its result:
  SELECT COUNT(*) AS rows, COUNT(DISTINCT {key}) AS keys FROM {table}
  -> rows: {n}, keys: {n}   PASS / FAIL
A FAIL is not a reason to pick a different key silently - it is a finding. Record what the
duplicates are (late re-deliveries? a missing qualifier in the key? genuine duplicates?).
This test is the highest-value five minutes in the whole exercise. Show it, never assert it.

## 3. Schema
| Column | Type | Nullable | Range / enum | Meaning |
Meaning, not type, for any column whose name does not fully explain it.
Types are what you specify, not what a reader infers.

## 4. Load semantics
Append / replace-partition / merge / full-reload, and WHY that choice.
Partition key, and the partition grain.
Dedup rule: the key it dedups on, and which record wins on collision (latest by what column?).
Idempotency: re-running the same input produces the same output - state it, and how it is proved.

## 5. Expected volume
Rows per load, and the normal range. The range is what makes a volume check possible.

## 6. Validation rules - what makes data acceptable
| Rule | Threshold | On failure (reject / quarantine / alert) |
Every rule needs both a threshold and an action. A rule with no action is a comment.
Include the four that never raise an error on their own:
  - rows in = rows out
  - types are what section 3 specifies, not what got inferred
  - the dedup key actually deduped
  - the partition replaced is the partition intended

## 7. Late and out-of-order data
How late can a record arrive and still be accepted; what happens to one that arrives later.
Whether the partition it belongs to is rewritten, and what that does to anything downstream.

## 8. Schema drift policy
A new column appears: accept / ignore / fail. A column disappears: ? A type changes: ?
Decide this now. Undecided drift policy is decided at 3am by whoever is on call.

## 9. Versioning and breaking changes
What counts as breaking here (grain change, key change, partition change, column removal,
type narrowing). Who must be told, and which downstream consumers are affected.

## 10. Open questions
## 11. References
```

**Rules specific to this template**

- **Section 1 is a gate, not a field.** No grain, no contract. This is the one place in the whole
  chapter where "I don't know" halts the work instead of flowing to *Open questions*.
- **Section 2 shows its working.** The uniqueness result is displayed — query and numbers. A
  contract asserting a key without a test is the single most expensive artifact in this chapter.
- **A FAIL is a finding, not a retry.** Do not search for a key that passes. Report the duplicates
  and what they mean.
- **Every validation rule carries an action.** `reject` / `quarantine` / `alert`. Nothing else.

---

## TMP.MODEL — the model skill

`TMP.MODEL`

**Stage: Processed. Written before the transformation is built.** This is the design the
transformation implements, in enough detail that two people would build the same thing.

A filled example lives at `APX.MODELSPEC` in [Chapter 11](11%20APX%20%23%20Worked%20artifacts.md).

```
# Model: {subject area}

topic: TRF.MODEL
contracts: {the TMP.CONTRACT artifacts this reads}
owner: {accountable human}
version: {n}
last_verified: {YYYY-MM-DD}

## 1. Business process
The process being modelled, and the questions this model must answer. If it cannot name a
question a human actually asks, it is a table, not a model.

## 2. Grain
One sentence per fact table. Same rule as the contract: unwritable grain stops the work.

## 3. Dimensions
| Dimension | Key | SCD type | Source | Conformed with |
"Conformed with" is the column that stops a second, incompatible customer dimension existing.

## 4. Facts
| Fact table | Grain | Fact type | Measures | Additive? |
Fact type: transaction / periodic snapshot / accumulating snapshot.
Additivity per measure - the full declaration lives in TMP.DEFINITION, but a measure that is
not plainly additive is flagged here so nobody sums it in the meantime.

## 5. Allocated / amortised measures  (TRF.AMORT)
Does any measure here get EARNED or CONSUMED over a period rather than at one instant -
a subscription, licence, contract, warranty, prepaid balance, depreciating asset?
  [ ] No - say so in one line and move on.
  [ ] Yes - this is a SEPARATE fact table at a different grain. Fill in everything below.

Booking fact:     one row per {contract}            - grain: ...
Allocated fact:   one row per {contract} per {period} - grain: ...
Balance fact:     one row per {contract} per period-end (semi-additive) - grain: ...

The spreading rule, stated as four decisions (each has a defensible wrong answer):
| Decision | Chosen | Why |
| Basis: straight-line / by days in period / usage / milestone | | |
| Stub periods: part-period at each end, or shift to whole periods | | |
| Residual: which single period absorbs the rounding remainder | | |
| Period boundary: inclusive/exclusive, and timezone | | |

Mid-term change behaviour - REQUIRED, not optional:
- What an upgrade / downgrade / cancellation / extension does to already-written periods.
- Therefore the incremental strategy: partition-replace by event date DOES NOT WORK here
  (the row's correct value depends on facts that arrive later). State what you use instead -
  merge on (contract, period), or delete-and-reinsert by contract.
- Whether a CLOSED period may be restated, or is frozen with the difference posted to the
  current period. Decide here; deciding it later means deciding after someone quoted the number.

Volume estimate: {contracts} × {periods per contract} = {rows}. This table routinely outgrows
its parent by two orders of magnitude.

## 6. Join paths and cardinality
| From | To | On | Cardinality | Fans out? |
Mark every join that multiplies rows. Unmarked fan-out is the most common cause of a metric
that is quietly 3x too large. The period spine join in section 5 is a deliberate fan-out -
mark it, and state the expected multiplier.

## 7. Constraints (the non-functional requirements)
Freshness, query latency, retention, concurrency, cost ceiling. Numbers, not adjectives.

## 8. Stages, sizing and materialisation
Modelling is not only moving data from A to B. State all four:
- ZONES: which stages this data passes through (landing -> raw -> processed -> published) and
  what is true of it at each. Name anything that skips a zone, and why.
- SIZING: rows and bytes per load, and at rest after {N} months. Growth rate. The number that
  decides partitioning is the number at the END of the retention window, not today's.
- INCREMENTS: what one increment IS (a day? an hour? a delivery?), and the strategy -
  partition replace / merge on key / full reload - consistent with TMP.CONTRACT 4.
- MATERIALISATION: view / table / incremental, partitioning, clustering, and why each.
A model that states materialisation without sizing has guessed at the partition key.

## 9. Tests
| Test | What it proves | Where it runs |
At minimum: grain uniqueness per fact table, referential integrity per dimension key,
and a row-count reconciliation against the contract.
If section 5 is in use, the arithmetic reconciliations of RPT.AMORT are MANDATORY here -
row counts prove nothing about generated rows.

## 10. What would make this better, and is not being done now
Deliberate debt, recorded. This section is what makes the artifact honest rather than
aspirational, and it is the first thing a reviewer should read.

## 11. Open questions
## 12. References
```

**Rules specific to this template**

- **Mark every fan-out.** Section 6's last column is the one that earns the template its keep.
- **Section 5 is a fork in the road, not a footnote.** "Yes" means a second fact table at a
  different grain — not a column added to an existing one. Amortisation cannot be handled in the
  reporting SQL, and a grain change discovered after the fact is the most expensive correction in
  the Book.
- **Numbers in section 7.** "Fast" and "fresh" are not constraints. "p95 under 2s" and "no older
  than 6h at 09:00 local" are.
- **Section 8 has four parts and all four are answers.** Zones, sizing, increments,
  materialisation. Sizing projected to the end of retention, not today's row count.
- **Section 10 is mandatory and may not be empty.** An empty debt section means the author did not
  look, not that there is none.

---

## TMP.DEFINITION — the definition skill

`TMP.DEFINITION`

**Stage: Published. Written before the first report ships.** One entry per metric. This is where
the business and the warehouse agree on what a word means, and it is the artifact most likely to
be skipped on the grounds that "everyone knows what revenue means".

A filled example lives at `APX.METRIC` in [Chapter 11](11%20APX%20%23%20Worked%20artifacts.md).

```
# Metric: {metric key}

topic: RPT.METRICS
model: {the TMP.MODEL artifact this reads}
owner: {named business owner - a person, not a team}
version: {n}
last_verified: {YYYY-MM-DD}

## 1. Plain-language definition
What a non-technical reader would say this measures. One sentence, no SQL.

## 2. Formula
The computation, over named columns of named tables.

## 3. Grain and unit
The grain it is defined at, and the unit (currency, count, ratio, percentage points).
A ratio states its numerator and denominator explicitly.

## 4. Additivity - MANDATORY
additive / semi-additive (not summable over {dimension}) / non-additive (never summed -
recompute from components).
There is no fourth option and no blank. A metric whose additivity is unstated will be summed
by someone, somewhere, and the number will be wrong in a way nobody notices for a quarter.

## 5. Earned over time?  (RPT.AMORT)
Is this measure earned, consumed or accrued over a period rather than at one instant?
  [ ] No - one line saying so.
  [ ] Yes - then "{this metric}" is NOT ONE METRIC and this entry is incomplete until split:

| Variant | This entry's key | Grain | Additive over time? |
| Booked / billed - what was contracted or invoiced | {key}_booked | per contract | yes |
| Recognised / amortised - what was earned | {key}_recognised | per contract per period | yes |
| Deferred - what is still owed | deferred_{key}_balance | per contract per period-end | NO - semi-additive |

Rules:
- An unqualified name ("revenue") is a defect. Three people will read it three ways in the
  same meeting. Name the variant in the key.
- The allocated fact behind the recognised variant is specified in TMP.MODEL section 5. If it
  does not exist yet, this entry blocks on it - do not define a recognised metric over a model
  that cannot produce it.
- Control totals, MANDATORY when this section is in use. State each as a query and its result:
    completeness: SUM(recognised) per contract = contract value (± stated tolerance)
    roll-forward: opening deferred + booked - recognised = closing deferred, per period
    residual:     the rounding remainder lands in exactly one chosen period
    no orphans:   one row per period between start and end, no gaps
    restatement:  re-running a closed period reproduces the published number
  The roll-forward is the one to build first: one identity, all three variants, and the thing
  finance already reconciles by hand.

## 6. Filters and exclusions
What is deliberately excluded (test accounts, internal traffic, cancelled orders, refunds)
and the rule that identifies each exclusion.

## 7. Time semantics
Event time or as-of time; which column; which timezone; how the reporting period is bounded
(inclusive/exclusive); and how a late-arriving record changes an already-published number.

## 8. Restatement policy
When a published number may change, who is told, and how the change is marked.
If section 5 is in use this is not a formality: a mid-term contract change rewrites past
periods by design, so either closed periods are frozen and the delta is posted to the current
period, or they are restated and the restatement is announced. Name which.

## 9. Ownership and change control
Who may change this definition, and what review a change requires. A metric definition that
anyone can edit is not a definition.

## 10. Known disagreements
Where another team computes something with the same name differently, and how they differ.
Naming the conflict is what prevents two dashboards quietly disagreeing forever.
The booked-vs-recognised confusion in section 5 is the most common entry in this section.

## 11. Open questions
## 12. References
```

**Rules specific to this template**

- **Section 4 has no blank state.** Additivity is declared or the entry is incomplete.
- **Section 5 splits the metric or closes itself.** "Yes" and a single undivided metric is the
  contradiction this template exists to catch.
- **The owner is a person.** A team cannot be asked what a metric means.
- **Section 10 is a feature.** Recorded disagreement is cheaper than discovered disagreement.

---

## TMP.OPS — the operations and alarms skill

`TMP.OPS`

**Written at design time, before the pipeline is built — not after it breaks.** This is the
artifact teams add during their first incident, which is the worst possible moment to be deciding
what "late" means.

`STD.DATA` A9 criterion 4 is the whole argument in one line: a pipeline is monitored for
**absence, lateness and volume — not only for errors**. A task that fails loudly is the easy case.
The expensive cases are the ones that succeed: a feed that never arrived, a load that ran on
yesterday's file, a day that landed at 3% of normal volume.

```
# Operations: {pipeline name}

topic: OPS.MONITORING
pipeline: {the TMP.PIPELINE artifact, or the design that will become it}
owner: {accountable human}
on-call: {rota or named human, and how they are reached}
version: {n}
last_verified: {YYYY-MM-DD}

## 1. The freshness promise
"{dataset} is no older than {N hours} by {clock time} {timezone}, on {which days}."
One sentence a business user could hold you to. If you cannot write it, there is no SLA -
say so here rather than implying one.

## 2. Signals - the four that matter, plus cost
| # | Signal | Check | Threshold | Runs where / when | Who is told | Channel |
| 1 | Absence    | did the expected delivery arrive at all?        | | | | |
| 2 | Lateness   | arrival vs the promise in section 1             | | | | |
| 3 | Volume     | rows/bytes vs the normal range (TMP.CONTRACT 5) | | | | |
| 4 | Quality    | the contract's validation rules failing         | | | | |
| 5 | Cost       | scan or compute above the ceiling (TMP.MODEL 7) | | | | |
Absence and lateness need a monitor that fires when NOTHING happens - a check that only runs
after a successful load cannot detect either. State explicitly what runs them.

## 3. Alarm placement - where in the flow, and what it means downstream
| Step | What is checked there | On breach: fail / quarantine / alert-and-continue | Blocks what downstream |
A validation that alerts but does not block is a decision, not an oversight - record which
it is. Mark the LAST gate before anything is published or sent; that one blocks by default.

## 4. Escalation
First notification: {who, channel, how quickly}.
If unacknowledged in {N}: {escalation}.
What the on-call person is expected to DO, not just be told. Point at section 6.

## 5. Noise control
What is deliberately NOT alarmed, and why. Known-flaky steps and their handling.
Expected quiet periods (weekends, holidays, source maintenance windows) that must not page.
An alarm that fires weekly and is ignored weekly is worse than no alarm - it trains the team
to ignore the channel. Name any you are retiring.

## 6. Runbook - symptom to first action
| Symptom (as the alert reads) | Likely cause | First action | Safe to re-run? |
Written so someone woken at 3am can act without reading the pipeline. Re-run safety comes
from TMP.PIPELINE 5; restate it here rather than making them look it up.

## 7. What carries this
The framework or service that actually runs each signal - see TMP.TOOLING. If a signal has
no owner-system, it is NOT monitored, however carefully it is specified above.

## 8. Open questions
## 9. References
```

**Rules specific to this template**

- **Section 1 or an explicit "no SLA".** An implied freshness promise is the one everybody
  assumes and nobody owns.
- **Absence and lateness must have a monitor that fires on nothing happening.** This is the single
  most common gap: every signal in section 2 is wired to a successful run, so a silent source
  looks healthy.
- **Every signal names a human and a channel.** "Logged" is not told.
- **Section 5 is not optional.** A design with no stated non-alarms is a design that will page on
  Sundays until someone mutes the channel.

---

## TMP.DIAGRAM — the flow diagram

`TMP.DIAGRAM`

**Every design carries one picture, and it is the first thing the reviewer looks at.** Prose cannot
show where a validation sits relative to a join; a diagram can, and a reviewer spots a missing gate
in a diagram in seconds.

Draw it as **text, in Mermaid flowchart syntax** — a notation, like SQL or Markdown, not a tool
(see *Notations are named*). That it is text is the durable part: the diagram lives inside the
document, diffs line by line, and survives any particular renderer. A diagram pasted in as an
image is a diagram nobody will update.

What it must show, and nothing more:

| Must appear | Why |
|---|---|
| Every **step**, in dependency order | the flow itself |
| Each **zone boundary** crossed (landing → raw → processed → published) | zone transitions are where contracts apply |
| Every **validation gate**, at the step it runs | the reviewer's main question: what is checked, where |
| Which gates **block** versus **alert and continue** | different line style; this is a real decision (`TMP.OPS` 3) |
| Every **output** a human or system consumes | reports, extracts, feeds |
| The **fan-out** points | a join that multiplies rows, and a period spine (`TRF.AMORT`) |

```
flowchart TD
  SRC[("{source} — {arrival}")] --> LAND["{NN_land_step}"]
  LAND --> V1{{"validate: schema, nulls, volume<br/>BLOCKS"}}
  V1 --> RAW["{NN_raw_model} — grain: {one row per …}"]
  RAW --> V2{{"validate: grain uniqueness, dedup proof<br/>BLOCKS"}}
  V2 --> PROC["{NN_join_step} — FAN-OUT ×{n}"]
  PROC --> V3{{"validate: referential integrity, row recon<br/>alerts only"}}
  V3 --> PUB["{NN_publish_step}"]
  PUB --> V4{{"LAST GATE — contract checks<br/>BLOCKS publish"}}
  V4 --> RPT["{report} → {destination}"]
```

**Rules**

- **A gate with no line style stated is a defect.** Blocking versus alerting is the decision the
  picture exists to expose.
- **Label the last gate.** Whatever is published or sent downstream of it is what the business
  sees; it blocks by default.
- **One diagram, one pipeline.** If it needs a legend of more than four marks, the pipeline wants
  splitting (`TMP.PIPELINE` rule 12).

---

## TMP.TOOLING — what already exists and must be used

`TMP.TOOLING`

**A junior who introduces a second orchestrator is a net negative**, however good the second one
is. Before proposing anything, establish what the team already runs and fit into it. Deviation is
allowed; silent deviation is not.

```
# Tooling: {pipeline name}

## 1. What is already in use
| Concern | Framework / service in use | How this pipeline uses it | Version / where configured |
| Orchestration        | {scheduler} | | |
| Transformation       | {SQL framework} | | |
| Data quality / tests | {test framework} | | |
| Monitoring / alerting| {service} | | |
| Reporting            | {BI tool or in-house} | | |
| Catalog / lineage    | {service} | | |
"None" is a valid answer and makes the next column a proposal rather than an integration.

## 2. What this work ADDS to each
Per row above: the new models, suites, DAGs, dashboards or jobs this pipeline contributes -
as additions to the existing project, named in that project's own conventions.

## 3. What this work proposes to introduce, if anything
Only where section 1 has a genuine gap. For each: what, why nothing existing covers it, what
it costs to run and to learn, and who will own it. A new tool with no named owner is debt.

## 4. Conventions inherited from each
The existing project's naming, layout, test and release conventions - cited, not restated.
Where this work deviates, the deviation and its reason.

## 5. Open questions
```

**Rules**

- **Extend before you introduce.** If a test framework is already running, the new data quality
  checks are suites in it, not a bespoke validation step.
- **Section 3 entries need a named owner.** Not a team — a person.
- **Name versions where behaviour depends on them.** "The scheduler" is not enough when a feature
  you rely on arrived in a specific release.

---

## TMP.PIPELINE — the pipeline skill

`TMP.PIPELINE`

**Written last, once the pipeline exists.** Everything above is design; this is operation. It
describes a thing that runs, so it can only be written — and verified — after a successful run.

A filled example lives at `APX.SKILL` in [Chapter 11](11%20APX%20%23%20Worked%20artifacts.md).

```
# Skill: {pipeline name} - {one-line what it produces}

pipeline: {workflow or DAG name} ({identifier})
topic: {Book topic IDs this pipeline mainly exercises}
owner: {named owner, or "UNKNOWN - confirm"}
version: {n}            (bump on every rewrite)
last_verified: {YYYY-MM-DD} against the running system
written_by: {person or agent}

## 1. Purpose and scope
The business process this serves (a process the business runs, not a report), what it produces,
and what is explicitly out of scope. 3-6 sentences.

## 2. Pipeline map
ASCII DAG of every step in dependency order:
  {step name} ({operator} - {what it does in 5-10 words})
      └── {child step} (...)
Then one line: how it is triggered (frequency / cron / on demand) and expected runtime.

## 3. Sources and targets
Inputs: each source with arrival schedule and owner/contact. Reference the TMP.SOURCE artifact.
Outputs: each table, file or report produced, with location.

## 4. Connections and infrastructure
| Connection | Type | Points to | Used by steps |
NEVER secrets, keys, passwords or tokens - name the connection item instead.

## 5. Steps
One sub-section per step: operator, connection, what the payload does in plain words (quote the
key lines, not the whole file), reads/writes, frequency and dependencies, and re-run safety -
yes/no and why (DROP/CREATE, partition replace, MERGE, append = NOT safe).

## 6. Data model
Per table written: grain as one sentence; business key and whether uniqueness is tested;
partition key; fact type; and a column table only for columns whose meaning is not obvious.
Reference TMP.CONTRACT and TMP.MODEL rather than restating them.

## 7. Transformations applied
Numbered steps in execution order, each with the rule it applies - dedup rule, filters, joins
(marking any that fan out), aggregations, derived columns.

## 8. Metrics
Reference the TMP.DEFINITION entries. Additivity is restated here because this is the artifact
an operator reads at 3am. "No metrics" is a valid, stated answer.

## 9. Quality checks and gates
| Check | Rule / threshold | Step that runs it | On failure |
Include what is MISSING: if nothing validates before publish, say so here.

## 10. Re-runs, backfills and late data
How to re-run one day and the whole history; is it idempotent and how is that proven;
late-arrival handling.

## 11. Edge cases
Specific, unguessable behaviours found in payloads, logs, run history or data. Each with its
handling. Aim for 4+ real items; never pad with generic ones.
This is the highest-value section in the artifact - it is unguessable by construction.

## 12. How to operate
Run the whole thing / one step; what runs downstream; what to confirm with a human first
(anything that writes or sends). Check status. Debug - where the usual errors show up.
Verify output - the read-only queries that prove a run worked.

## 13. Troubleshooting
| Symptom | Likely cause | Fix |
Built from real failures in run history first, then from structure.

## 14. Downstream consumers
Reports, pipelines, agents or skills that read these outputs. Changing grain, key or
partitioning here is a breaking change for them.

## 15. Definition-of-done status
| # | Criterion | Status (met / not met / unknown) | Evidence |
Against STD.DATA A9. This is a REPORT on the pipeline, not a to-do list - do not change the
pipeline while writing it.

## 16. Open questions
## 17. References
```

**Rules specific to this template**

- **`last_verified` means verified against a run**, not against a design document.
- **Section 11 is where the value is.** Four generic edge cases are worth less than one real one.
- **Section 15 reports; it does not fix.** An author who repairs the pipeline while documenting it
  produces an artifact that describes neither the old state nor the new.

---

## TMP.RULES — the checklist

`TMP.RULES`

Run this on every draft of any template above. All must pass. It is deliberately mechanical: a
checklist that requires judgement to apply is a checklist that gets skipped.

1. **Evidence, not guesses.** Every fact traces to a query result, a catalog fact, a log line or a
   named human. Anything else is an open question.
2. **Grain stated as a sentence** for every table, in every artifact that has tables.
3. **Grain and key proved, not asserted** — the uniqueness query and its result are shown.
4. **Additivity declared** for every metric. No blanks.
5. **Decisions carry reasons** wherever the reason is knowable.
6. **Edge cases are specific** to this subject. No generic filler.
7. **Every check has a threshold and an on-failure action.**
8. **Re-run safety stated** per step; idempotency stated for the whole.
9. **Fan-out marked** on every join that multiplies rows.
10. **Amortisation declared.** For every measure, stated whether it is earned at an instant or
    over a period. If over a period: the variants are named and split (`TMP.DEFINITION` 5), the
    allocated fact exists at its own grain (`TMP.MODEL` 5), and the roll-forward identity is
    shown with its result. An unqualified `revenue` fails this rule.
11. **No secrets** anywhere — no keys, passwords, tokens or full connection strings.
12. **Conventions inherited or deviations recorded**, citing [Chapter 13](13%20STD%20%23%20Standards.md).
13. **All sections present**, in order; a non-applicable section stays and says why in one line.
14. **Executable without guessing** — someone with only this artifact and the tools could do the
    work. Read the draft once as that person before submitting.
15. **Open questions are questions**, addressed to a named human, not a list of topics.
16. **Monitored for absence, lateness and volume** — not only for errors (`TMP.OPS` 2), with a
    monitor that fires when *nothing happens*, a named human and a channel per signal.
17. **A diagram, with every validation gate on it**, and blocking distinguished from alerting
    (`TMP.DIAGRAM`).
18. **Existing frameworks extended, not replaced** (`TMP.TOOLING`): anything newly introduced
    carries a reason and a named owner.

### The four you always verify

These never raise an error on their own, which is exactly why they are listed separately:

| # | Check | Why it is silent |
|---|---|---|
| 1 | rows in = rows out | a dropped file looks like a small day |
| 2 | types are what you specified | inference succeeds at producing the wrong type |
| 3 | the dedup key actually deduped | a non-unique key dedups to a number that looks plausible |
| 4 | the partition you replaced is the partition you meant | the wrong partition replaces cleanly |

> **If you grant an agent one capability from this chapter, make it the ability to see the result
> of its own load.** An agent that can run its check and read the answer catches all four. One
> that cannot will state all four as done.

**And a fifth, for generated rows.** The four above compare what arrived against what landed, so
they are blind to a table whose rows no source system sent — an allocated or amortised fact
(`TRF.AMORT`). There, `rows in = rows out` is meaningless and the equivalent check is arithmetic:
the spread amounts must sum back to the source total, and `opening + added − released = closing`
must hold every period. A spreading model without its completeness check is the clearest example
in this chapter of output that looks finished and is not.

---

## TMP.PROPOSAL — the approval envelope

`TMP.PROPOSAL`

A drafted artifact is not a skill until a human says so. This section defines the envelope it
travels in. It applies whether the author is a person or an agent, but it exists because of
agents: the failure it prevents is *slop at speed* — an artifact that is complete, well-formatted,
internally consistent, and wrong in the one field nobody re-derives.

**The flow.**

```
  human creates the consuming agent
            │
            ▼
  author drafts artifact(s) ──────▶ attached to the consuming agent, PENDING
            │                                    │
            │                                    ▼
            │                          human reviews - sees the evidence,
            │                          not just the prose
            │                                    │
            │                       ┌────────────┴────────────┐
            │                       ▼                         ▼
            │                   approved                  rejected
            │                       │                         │
            │                       ▼                         ▼
            └──────────▶  becomes that agent's      returned with the failing
                          own operating context      rule from TMP.RULES
```

**What the envelope must carry**, over and above the artifact itself:

| Field | Why |
|---|---|
| The filled template | the work |
| The evidence behind rules 1–4 | so review is verification, not re-derivation |
| Tool calls or queries used | reproducibility; also shows what was *not* checked |
| Open questions count | a draft with zero open questions on a new source is suspicious, not excellent |
| What the author could not check | the honest boundary of the artifact |
| Which conventions were inherited, and any deviation | ties it back to Chapter 13 |

**Rules of the envelope**

- **An author never approves its own artifact.** For agents this must be structural — the approve
  capability is not available to the drafting agent, rather than merely discouraged by its
  instructions.
- **The uniqueness test result is displayed in the proposal**, not referenced. If a reviewer has
  to go and run it, they will not.
- **Rejection names the rule.** "Fails `TMP.RULES` 3 — key asserted, no test shown" is actionable.
  "Needs work" is not.
- **Approval is scoped to a version.** Approving version 2 does not approve version 3; a
  re-draft re-enters the queue.
- **Zero open questions on a first-contact source is a review finding.** It means the author did
  not look for what it could not see.

> **The gate is not bureaucracy, it is the chapter's whole argument.** Every template above is
> built so that a wrong answer is visible at review time — grain is a sentence a human can
> disagree with, keys carry a test result, additivity is a declaration. Remove the review and the
> templates still produce the artifact; they just stop catching the thing they exist to catch.

---

## Adopting this chapter

1. **Fork it.** Copy into your repository next to [Chapter 13](13%20STD%20%23%20Standards.md).
2. **Cut what you do not have.** A team with no metric layer does not need `TMP.DEFINITION` yet;
   delete it rather than leaving it to rot half-filled.
3. **Wire the projections.** Decide where the operating copy of each template lives, and make the
   chapter the thing that generates it — never the other way round.
4. **Fill one real artifact per template** before rolling it out. A template nobody has filled
   contains at least one field that cannot be answered.
5. **Put rule 2 behind the gate first.** If you adopt only one thing from `TMP.PROPOSAL`, make it
   the displayed uniqueness test.

## Topics in this chapter

| Topic | Section |
|---|---|
| `TMP.OVERVIEW` | How to use this chapter — the five templates, when each is written, the filling contract |
| `TMP.SOURCE` | Source skill — landing stage; profile, arrival, format quirks |
| `TMP.CONTRACT` | Contract skill — raw stage; grain, proved key, validation rules |
| `TMP.MODEL` | Model skill — processed stage; dimensions, facts, join cardinality, **allocated/amortised facts** |
| `TMP.DEFINITION` | Definition skill — published stage; metric formula, additivity, **booked vs recognised vs deferred**, ownership |
| `TMP.PIPELINE` | Pipeline skill — written last; the 17-section operating artifact |
| `TMP.OPS` | Operations skill — the freshness promise, the five signals, alarm placement, escalation, runbook |
| `TMP.DIAGRAM` | The flow diagram — every step, zone boundary and validation gate, blocking vs alerting |
| `TMP.TOOLING` | What the team already runs, what this work adds to it, what it proposes to introduce |
| `TMP.RULES` | The 18-rule checklist, the four silent verifications, and the fifth for generated rows |
| `TMP.PROPOSAL` | The approval envelope — what a draft carries and what approval means |
