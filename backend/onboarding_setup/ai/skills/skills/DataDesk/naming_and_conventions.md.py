# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Installer context for Data Desk agents: naming rules and team conventions, as deviations from the Book's defaults.",
    # suggest: the installer edits this directly; an agent's proposed changes need a person's approval.
    "learning_mode": "suggest",
    "content": """\
# Naming and Conventions

The Book's defaults apply unless a line below says otherwise. Record a deviation here once, so every new
dataset inherits it instead of re-deciding it.

## Names (Book STD.DATA defaults)
- Facts: `fact_{subject}_{grain}`. Dimensions: `dim_{entity}`. Staging: `stg_{source}_{entity}`.
- Tasks: `NN_{verb}_{object}`, numbered in dependency order (`00_land_orders`, `01_stage_orders`).
- Workflow folders: one per pipeline, named after the data product.
- Deviations: UNFILLED.

## Conventions
- Every published table states its grain as one sentence of business language.
- Every metric declares its additivity.
- Every validation has a threshold and an on-failure action (fail, quarantine or alert).
- Timestamps are stored in UTC unless Domain and Measures says otherwise.
- Team-specific rules (review, ownership, documentation): UNFILLED.
""",
}
