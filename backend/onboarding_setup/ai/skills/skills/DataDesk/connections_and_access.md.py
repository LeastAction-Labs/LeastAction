# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Installer context for Data Desk agents: which connection item to use for what. Never secrets.",
    # suggest: the installer edits this directly; an agent's proposed changes need a person's approval.
    "learning_mode": "suggest",
    "content": """\
# Connections and Access

Which connection item to use for what. Name connection items only; never put a key, password, token or
connection string in this skill or in anything an agent writes.

| Purpose | Connection item | Notes |
|---|---|---|
| Bundled demo database | `Postgresql` | `postgres_demo_db`; demo data only |
| dbt runs | `DbtServer` | the bundled dbt server |
| Files in object storage | an AWS connection | read in place with inspect_data (DuckDB); UNFILLED: which one |
| Your warehouse | UNFILLED | |
| Notifications and alarms | UNFILLED | e.g. a Slack or email connection used by actions |

## Access rules
- Who may read which zones, and which data is sensitive (PII, finance): UNFILLED.
- Agents read with inspect_data (read-only). Anything that writes runs as a task inside an approved step.
""",
}
