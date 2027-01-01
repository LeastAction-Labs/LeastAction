# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
from src.common.logger.logger import log_error, log_info
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.step_check import CHECK_SECONDS, check_step


def run(least_action_action_object, step, **kwargs):
    try:
        catalog = CatalogClient(
            least_action_action_object.get("user_access_token"), timeout=CHECK_SECONDS
        )
        done, message = check_step(catalog, least_action_action_object, step)
    except CatalogError as e:
        log_error("action", "run", "run_status", str(e))
        return False
    log_info("action", "run", "step_done" if done else "step_not_done", message)
    return done
"""
}

action_variables = {"step": "analytics.orders"}

connection = {}

# Runs in the API through POST /api/v1/action/sync and returns its result to the page.
sync = True

prompt = "Checks whether one step of a stage's pipeline is done in the scheduled run for the task's date."

install_docs = """# LeastActionCheckRunStep — Install Guide

No extra packages. The code it uses is part of the backend image.
"""

guide_docs = """# LeastActionCheckRunStep — Action Guide

Add it to a validation's pre_actions. The validation then waits until the step it checks, such as
a table, a dbt model or an Airflow task, is done.

It works with every service: it asks the stage's run status action, which is named in the stage's
settings, and the run details action that belongs to it, at most once a minute.

## Action variables

    {"step": "analytics.orders"}

step is the name of a job of the run, as the Jobs view of the Git tab shows it.

## Returns

True when the latest scheduled run that started at or after the task's logical date completed the
step. If the step fails, the next scheduled run that completes it lets the validation continue.
Runs that a person started do not count.
"""

description = "Checks whether one step of a stage's pipeline is done."

publisher = "LeastAction"

metadata = {
    "service": "LeastAction",
    "category": "Staging",
    "tags": ["staging", "dependency", "sensor"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
