# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient
from src.core.staging.validations import Reader, validation_status


def run(least_action_action_object, project_laui, limit=20, fresh=False, **kwargs):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    user = str(least_action_action_object.get("user_laui"))
    return validation_status(Reader(catalog, project_laui, user, fresh=bool(fresh)), int(limit))
"""
}

action_variables = {"project_laui": "", "limit": 20}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

prompt = "Counts the jobs and validations of every commit of a project."

install_docs = """# LeastActionGitValidationStatus — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionGitValidationStatus — Action Guide

Reads the settings of both stages and, for each commit, its run and the number of jobs and
validations in every state.

## When to use it

The project's Git tab calls it when the page loads. It only counts tasks the user may view. For
the validations behind a number, use LeastActionGitValidationDetails.

## Action variables

- project_laui: the project.
- limit: how many of the newest commits to count.
- fresh: true to ask Git and the pipeline's service again instead of using an answer from a few
  seconds ago.

## Returns

`scheduler_running`, `stages` (settings, monitor, runs, schedule) and `commits`. `complete` is
false while the jobs of a run are read for the first time; ask again after a few seconds.

See the documentation: CI/CD, Project staging page.
"""

description = "Counts the jobs and validations of every commit of a project."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "git"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
