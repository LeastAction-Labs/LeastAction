# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient
from src.core.staging.validations import Reader, past_results, validation_details


def run(
    least_action_action_object,
    project_laui,
    stage="beta",
    commit="",
    states=None,
    search="",
    limit=50,
    page_token=None,
    task_laui=None,
    fresh=False,
    **kwargs,
):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    user = str(least_action_action_object.get("user_laui"))
    reader = Reader(catalog, project_laui, user, fresh=bool(fresh))
    if task_laui:
        return past_results(reader, task_laui, int(limit))
    return validation_details(reader, stage, commit, states, search, int(limit), page_token)
"""
}

action_variables = {"project_laui": "", "stage": "beta", "commit": "", "limit": 50}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

prompt = "Lists the validations of a commit, page by page."

install_docs = """# LeastActionGitValidationDetails — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionGitValidationDetails — Action Guide

Returns one page of the validations of a stage, and what each says about one commit.

## Action variables

- project_laui, stage (beta or prod) and commit.
- states: only these, out of failed, blocked, running, waiting and passed.
- search: part of the name of the validation or of the job it waits for.
- limit: 1 to 100. page_token: from the previous page.
- task_laui: instead of a commit, the past results of this validation with their checks.

## Returns

`items`, `next_page_token`, `total` and `counts`. Each item has `result`, `reason` (for example
"blocked by orders, which failed") and the `run` that counts for the commit.

See the documentation: CI/CD, Project staging page.
"""

description = "Lists the validations of a commit, page by page."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "git", "validation"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
