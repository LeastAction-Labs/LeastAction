# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Fills the Git tab of the sample project with real work.

Two workflows build a small dbt project from the Git server `git-demo`: the branch beta into the
schema shop_beta of `postgres-demo`, and prod into shop_prod. The validations come from the same
repository and query those tables. See docs/08-cicd/03-dbt-staging-demo.md.
"""

import json
import os
from datetime import UTC, datetime, timedelta

import requests
from bson import ObjectId

from src.core.staging.catalog import CatalogClient
from src.core.staging.schedule import previous_run
from src.core.staging.start import start_stage

REPO_URL = "git://git-demo/shop"
FREQUENCY = "0 * * * *"
FRESH = timedelta(hours=1)
# {job: the jobs it waits for}. Every job is one task that runs one dbt model.
JOBS = {
    "seed": [],
    "stg_customers": ["seed"],
    "stg_orders": ["seed"],
    "stg_payments": ["seed"],
    "customers": ["stg_customers", "stg_orders"],
    "orders": ["stg_customers", "stg_orders"],
    "daily_revenue": ["orders", "stg_payments"],
}


async def seed_staging_demo(
    db, ids: dict, workflows: str, all_items: dict, create_item, token: str
):
    """`ids` holds the project and the account, `workflows` is the folder of the workflows."""
    project = ids["project_laui"]
    # Only docker-compose.yml sets this: a production server should not run a demo every hour.
    if os.getenv("DBT_STAGING_DEMO", "false").lower() != "true":
        print("[setup] DBT_STAGING_DEMO is not true; the dbt staging demo is not created")
        return
    folder = await db["items"].find_one({"_id": ObjectId(project)})
    status = (folder.get("folder_metadata") or {}).get("cron_status")
    deleted = await db["items"].find_one(
        {
            "item_type": "folder.workflow",
            "name": {"$in": ["shop_beta", "shop_prod"]},
            "project_laui": ObjectId(project),
            "deleted_at": {"$ne": None},
        }
    )
    catalog = CatalogClient(token)
    if deleted:
        print("[setup] The dbt staging demo was deleted; it is not created again")
    elif catalog.child("folder.workflow", project, "beta_monitor"):
        # Setup runs again on every upgrade. From here on the demo belongs to its users.
        print("[setup] The Git tab is already set up; it is left as it is")
    else:
        await _create(catalog, ids, workflows, all_items, create_item)

    # On an older installation a first start would run everything the sample workflows missed
    # since then, so that is left to a person. New containers end every scheduler: one that was
    # running goes on.
    age = datetime.now(UTC) - ObjectId(project).generation_time
    if status in ("RUNNING", "STARTED") or (status is None and age < FRESH):
        _start_scheduler(catalog, project)
        print("[setup] The scheduler of the sample project is running")
    elif status is None:
        print("[setup] Start the sample project's scheduler on its Scheduler tab to run the demo")


async def _create(catalog, ids, workflows, all_items, create_item) -> None:
    project = ids["project_laui"]
    # Prod first, so the validation that compares beta with prod finds its tables.
    for stage in ("prod", "beta"):
        workflow = (
            await create_item(
                {
                    "item_type": "folder.workflow",
                    "name": f"shop_{stage}",
                    "parent_laui": workflows,
                    **ids,
                }
            )
        )["item_laui"]
        for job, parents in JOBS.items():
            await create_item(_task(all_items, ids, workflow, stage, job, parents))
        result = start_stage(
            catalog,
            project,
            stage,
            {
                "git": {
                    "repo_url": REPO_URL,
                    "branch": stage,
                    "folder_path": "validations",
                    "connection": "GithubToken",
                    "connections": {"warehouse": "dbt_postgresql"},
                },
                "run_status": {
                    "action": "LeastActionWorkflowRunStatus",
                    "variables": {"workflow_laui": workflow},
                },
                "schedule": FREQUENCY,
                "parameters": {"schema": f"shop_{stage}"},
            },
        )
        print(f"[setup] Started {stage} of the dbt staging demo", *result["warnings"])


def _start_scheduler(catalog: CatalogClient, project: str) -> None:
    response = requests.post(
        f"{catalog.base_url}/cron/manage",
        json={"project_laui": project, "action": "START"},
        headers=catalog.headers,
        timeout=60,
    )
    if response.status_code not in (200, 201, 409):  # 409: it already runs
        raise RuntimeError(f"The scheduler did not start: {response.text[:300]}")


def _task(all_items, ids, workflow, stage, job, parents) -> dict:
    pre_actions = [
        {
            "laui": all_items["action"]["LeastActionLabs/LeastActionCheckIfParentsAreDone"],
            "action_variables": {
                "parents": [
                    {
                        "task_name": parent,
                        "project_laui": "{{ project_laui }}",
                        "account_laui": "{{ account_laui }}",
                        "partition": "{{ partition }}",
                    }
                    for parent in parents
                ]
            },
        }
    ]
    return {
        "item_type": "task",
        "name": job,
        "description": "Loads the sample data" if job == "seed" else f"Builds the dbt model {job}",
        "partition": stage,
        "parent_laui": workflow,
        "operator_laui": all_items["operator"]["DBT/DBTRunModel"],
        "connection_laui": all_items["connection"]["DBT/DbtServer"],
        "frequency": FREQUENCY,
        "start_date": previous_run(FREQUENCY).isoformat(),
        "end_date": (datetime.now(UTC) + timedelta(days=3650)).isoformat(),
        "total_retries": 3,
        "retry_interval": 2,
        "payload": json.dumps({"model": job, "git_branch": stage, "schema": f"shop_{stage}"}),
        "actions": {"pre_actions": pre_actions if parents else [], "post_actions": []},
        **ids,
    }
