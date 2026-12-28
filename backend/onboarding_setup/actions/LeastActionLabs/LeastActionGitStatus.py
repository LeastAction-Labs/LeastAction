# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient
from src.core.staging.git_status import git_status


def run(least_action_action_object, project_laui, limit=30, **kwargs):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    return git_status(catalog, project_laui, int(limit))
"""
}

action_variables = {
    "project_laui": "",
    "limit": 30
}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

prompt = "Reads the latest commits of a project's beta and prod branches from Git."

install_docs = """# LeastActionGitStatus — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionGitStatus — Action Guide

Reads the latest commits of a project's beta and prod branches from Git.

## When to use it

The project's Git tab calls it when the page loads. It only reads.

## Action variables

    {
      "project_laui": "",
      "limit": 30
    }

## Returns

`branches`, `beta` (commits, newest first), `prod_only` (prod commits not merged from beta),
`graph` (parents of each commit) and `error`.

See the documentation: CI/CD, Project staging page.
"""

description = "Reads the latest commits of a project's beta and prod branches from Git."

publisher = "LeastAction"

metadata = {
    "service": "Git",
    "category": "Staging",
    "tags": ["staging", "git"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
