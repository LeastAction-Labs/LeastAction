# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Tells whether a stage's pipeline has completed one step (LeastActionCheckRunStep)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from src.core.staging.cache import cached
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.schedule import parse_time
from src.core.staging.stage import find_run_details, find_run_status, load_project, load_stage

# The API waits for this check before it starts a task. If all its processes wait, none can answer
# the check, so it must give up soon. The next try is a minute later.
CHECK_SECONDS = 8


def check_step(
    catalog: CatalogClient, action_object: dict[str, Any], step: str
) -> tuple[bool, str]:
    """The scheduler repeats a waiting task's pre-actions every few seconds, so the tasks on a
    worker share one answer for a minute."""
    task = action_object.get("task") or {}
    since = task.get("logical_date")
    if not since:
        raise CatalogError("The task has no logical_date")
    since = parse_time(since) if isinstance(since, str) else since
    project_laui, stage = str(task.get("project_laui")), str(task.get("partition"))
    # Results are only shared between tasks of the same person.
    key = f"{action_object.get('user_laui')}/{project_laui}/{stage}"

    def read_runs() -> dict[str, Any]:
        settings = load_stage(catalog, load_project(catalog, project_laui), stage).run_status
        if not settings.get("action"):
            raise CatalogError(f"The {stage} stage has no run_status action")
        found = catalog.run_sync_action(find_run_status(catalog, settings, project_laui))
        return {
            "runs": found["runs"],
            "details": find_run_details(catalog, settings, project_laui),
        }

    found = cached(f"check/{key}", read_runs)
    run = scheduled_run(found["runs"], since)
    if not run:
        return False, "The scheduled run has not started yet"

    def read_jobs() -> dict[str, Any]:
        details = found["details"]
        jobs = catalog.run_sync_action(
            {
                **details,
                "action_variables": {**details["action_variables"], "run_id": run["id"]},
                "view": {"limit": 0, "index": True, "wait": 5, "ended": run["end"]},
            }
        )
        if jobs["error"]:
            raise CatalogError(jobs["error"])
        return jobs.get("index") if jobs["complete"] else None

    jobs = cached(f"check/{key}/{run['id']}/{run['end']}", read_jobs)
    if jobs is None:
        return False, "The jobs of the run are being read"
    return step_status(jobs, step)


def scheduled_run(runs: list[dict[str, Any]], since: datetime) -> dict[str, Any] | None:
    """The latest scheduled run for the task's date. `runs` is newest first."""
    since = (since if since.tzinfo else since.replace(tzinfo=UTC)) - timedelta(minutes=1)
    return next(
        (r for r in runs if r["scheduled"] and r["start"] and parse_time(r["start"]) >= since),
        None,
    )


def step_status(jobs: dict[str, list[Any]], step: str) -> tuple[bool, str]:
    if step not in jobs:
        return False, f"{step} is not in the run"
    state = jobs[step][0]
    if state == "succeeded":
        return True, f"{step} is done"
    if state in ("failed", "skipped", "cancelled"):
        return False, f"{step} is {state}; waiting for a run that completes it"
    return False, f"{step} is {state}"
