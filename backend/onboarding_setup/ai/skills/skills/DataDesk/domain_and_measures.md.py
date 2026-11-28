# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Installer context for Data Desk agents: the business rules a model depends on - calendar, timezone, close rules, recognition and allocation policy, the metric registry.",
    # suggest: the installer edits this directly; an agent's proposed changes need a person's approval. Review it every quarter.
    "learning_mode": "suggest",
    "content": """\
# Domain and Measures

The business rules the expensive modelling decisions depend on. None of these can be inferred from data,
so an agent asks for any it needs while it is still `UNFILLED`. This skill ages fastest: review it every
quarter, and when the fiscal calendar or close schedule changes.

## Calendar and time
- Fiscal calendar (year start, period boundaries, 4-4-5 or calendar months): UNFILLED.
- Business timezone, and the timezone of each source's timestamps: UNFILLED.

## Close and restatement
- When a period closes, and whether a closed period may be restated or is frozen: UNFILLED.
- Who may approve a restatement: UNFILLED.

## Recognition and allocation
- Is revenue (or any other measure) earned over a period? If so: the basis (straight-line, by days, by
  usage), stub-period handling, where the rounding residual goes, and the boundary rule: UNFILLED.
- When it applies, "revenue" is three metrics: booked, recognised and deferred (Book RPT.AMORT).

## Metric registry and conformed dimensions
- Existing metric definitions and their owners: UNFILLED.
- Conformed dimensions every model must reuse (customer, product, date): UNFILLED.
""",
}
