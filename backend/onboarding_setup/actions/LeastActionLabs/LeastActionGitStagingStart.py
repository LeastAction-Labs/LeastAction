# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.start import StartError, start_stage


def run(least_action_action_object, project_laui, stage, settings=None, **kwargs):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    try:
        return start_stage(catalog, project_laui, stage, settings)
    except (CatalogError, StartError, ValueError) as e:
        return {"stage": stage, "error": str(e)}
"""
}

action_variables = {
    "project_laui": "",
    "stage": "beta",
    "settings": {
        "git": {
            "repo_url": "https://github.com/org/repo.git",
            "branch": "beta",
            "folder_path": "validations",
            "connection": "GithubToken",
            "connections": {
                "warehouse": "warehouse_beta"
            }
        },
        "run_status": {"action": "GCPDataformRunStatus", "connection": "dataform_beta", "variables": {}},
        "parameters": {
            "dataset": "shop_beta"
        }
    }
}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

prompt = "Creates the folders, settings and Git monitor task of a beta or prod stage."

install_docs = """# LeastActionGitStagingStart — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionGitStagingStart — Action Guide

Creates the folders, settings and Git monitor task of a beta or prod stage.

## When to use it

The Start button on the project's Git tab calls it. It is safe to repeat: existing items are kept.

## Action variables

    {
      "project_laui": "",
      "stage": "beta",
      "settings": {
        "git": {
          "repo_url": "https://github.com/org/repo.git",
          "branch": "beta",
          "folder_path": "validations",
          "connection": "GithubToken",
          "connections": {
            "warehouse": "warehouse_beta"
          }
        },
        "run_status": {"action": "GCPDataformRunStatus", "connection": "dataform_beta", "variables": {}},
        "parameters": {
          "dataset": "shop_beta"
        }
      }
    }

## Returns

The created items' ids, `schedule` and `warnings`, or `error`.

See the documentation: CI/CD, Project staging page.
"""

description = "Creates the folders, settings and Git monitor task of a beta or prod stage."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "git"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
