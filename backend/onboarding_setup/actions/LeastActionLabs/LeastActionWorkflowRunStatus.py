# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient
from src.core.staging.workflow_runs import workflow_runs


def run(least_action_action_object, workflow_laui, limit=10, **kwargs):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    return workflow_runs(catalog, workflow_laui, int(limit))
"""
}

action_variables = {"workflow_laui": "", "limit": 10}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

# The API checks every result against this format.
output_format = "run_status"

prompt = "Reports the latest runs of a LeastAction workflow in the run_status format."

install_docs = """# LeastActionWorkflowRunStatus — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionWorkflowRunStatus — Action Guide

For a pipeline that LeastAction runs itself, with any operator: dbt, SQL, Python and others. Returns the
latest runs without their jobs.

The workflow folder is the pipeline, its tasks are the jobs, and all tasks with the same logical
date are one run. A task tells which Git commit it ran by returning `commit` in its result, as
DBTRunModel does. Without it, the page uses the commit that was synced when the run started.

Name it in the stage's settings:

    "run_status": {
      "action": "LeastActionWorkflowRunStatus",
      "variables": {"workflow_laui": "<id of the workflow folder>"}
    }

See the documentation: CI/CD, Project staging page.
"""

description = "Reports the latest runs of a LeastAction workflow in the run_status format."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "workflow", "dbt", "run-status"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
