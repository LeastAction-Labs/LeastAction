# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.core.staging.catalog import CatalogClient
from src.core.staging.workflow_runs import workflow_run_jobs


def run(least_action_action_object, workflow_laui, run_id, **kwargs):
    catalog = CatalogClient(least_action_action_object.get("user_access_token"))
    return workflow_run_jobs(catalog, workflow_laui, run_id)
"""
}

action_variables = {"workflow_laui": "", "run_id": ""}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

# The API checks every result against this format.
output_format = "run_details"

prompt = "Lists the jobs of one run of a LeastAction workflow in the run_details format."

install_docs = """# LeastActionWorkflowRunDetails — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionWorkflowRunDetails — Action Guide

For a pipeline that LeastAction runs itself, with any operator: dbt, SQL, Python and others. Returns the
jobs of one run.

The workflow folder is the pipeline, its tasks are the jobs, and all tasks with the same logical
date are one run. A task tells which Git commit it ran by returning `commit` in its result, as
DBTRunModel does. Without it, the page uses the commit that was synced when the run started.

Name it in the stage's settings:

    "run_status": {
      "action": "LeastActionWorkflowRunStatus",
      "variables": {"workflow_laui": "<id of the workflow folder>"}
    }

LeastAction finds this action by its name.

See the documentation: CI/CD, Project staging page.
"""

description = "Lists the jobs of one run of a LeastAction workflow in the run_details format."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "workflow", "dbt", "run-details"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
