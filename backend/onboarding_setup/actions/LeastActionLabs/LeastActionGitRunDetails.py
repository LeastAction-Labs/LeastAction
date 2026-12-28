# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient
from src.core.staging.run_details import read_project


def run(least_action_action_object, project_laui, max_runs=30, **kwargs):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    return read_project(catalog, project_laui, int(max_runs))
"""
}

action_variables = {
    "project_laui": "",
    "max_runs": 30
}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

prompt = "Reads the Git monitors, validations and past validation runs of a project."

install_docs = """# LeastActionGitRunDetails — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionGitRunDetails — Action Guide

Reads the Git monitors, validations and past validation runs of a project.

## When to use it

The project's Git tab calls it when the page loads. It only shows tasks the user may view.

## Action variables

    {
      "project_laui": "",
      "max_runs": 30
    }

## Returns

`scheduler_running` and, for each stage, `started`, `settings`, `monitor` and `validations`
with their latest `runs`.

See the documentation: CI/CD, Project staging page.
"""

description = "Reads the Git monitors, validations and past validation runs of a project."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "git"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
