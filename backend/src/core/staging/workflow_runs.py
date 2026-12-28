# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Pipelines that LeastAction runs itself, in the run_status and run_details formats.

One workflow folder is the pipeline, its tasks are the jobs, and everything its tasks did for the
same logical date is one run. It works for any operator. A task tells which commit it ran by
returning `commit` in its result.
"""

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from src.common.config import Config
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.schedule import parse_time
from src.core.staging.task_history import TASK_FIELDS, histories

STATES = {
    "success": "succeeded",
    "error": "failed",
    "fail": "failed",
    "timeout": "failed",
    "cancelled": "cancelled",
    "running": "running",
    # The run was cut off before it could report a result.
    "unknown": "failed",
}
RUNS_PER_TASK = 60


def workflow_runs(
    catalog: CatalogClient, workflow_laui: str, limit: int = 10, logs_dir: Path | None = None
) -> dict[str, Any]:
    tasks = _read(catalog, workflow_laui, logs_dir)
    crons = Counter(t["frequency"] for t in tasks if t.get("frequency") not in (None, "ADHOC"))
    link = {
        "itemtype": "folder.workflow",
        "itemname": catalog.get(workflow_laui)["name"],
        "laui": workflow_laui,
    }
    url = f"/path?{urlencode(link)}"
    runs = [_run(tasks, date, url) for date in _dates(tasks)[: max(1, int(limit))]]
    schedule = {"cron": crons.most_common(1)[0][0], "time_zone": "UTC"} if crons else None
    return {"runs": runs, "schedule": schedule}


def workflow_run_jobs(
    catalog: CatalogClient, workflow_laui: str, run_id: str, logs_dir: Path | None = None
) -> dict[str, Any]:
    jobs = _jobs(_read(catalog, workflow_laui, logs_dir), run_id)
    if not jobs:
        raise CatalogError(f"The workflow has no run for {run_id}")
    # A task can be repeated for its date, so a finished run is not final.
    return {"state": _state(jobs), "final": False, "items": [job for job, _ in jobs]}


def _read(catalog, workflow_laui: str, logs_dir: Path | None) -> list[dict[str, Any]]:
    if not workflow_laui:
        raise CatalogError('Set "workflow_laui" to the workflow folder that runs the pipeline')
    tasks = catalog.search(
        "task", include=[*TASK_FIELDS, "frequency", "logical_date"], parent_laui=workflow_laui
    )
    if not tasks:
        raise CatalogError("The workflow has no tasks that you can view")
    runs = histories(logs_dir or Config().logs_dir, workflow_laui, tasks, RUNS_PER_TASK)
    return [{**task, "runs": runs[task["laui"]]} for task in tasks]


def _dates(tasks: list[dict[str, Any]]) -> list[str]:
    dates = {run["logical_date"] for task in tasks for run in task["runs"] if run["logical_date"]}
    return sorted(dates, reverse=True)


def _jobs(tasks: list[dict[str, Any]], date: str) -> list[tuple[dict[str, Any], str | None]]:
    """Every task's latest attempt for the date, with the commit it ran."""
    jobs = []
    for task in tasks:
        run = next((r for r in task["runs"] if r["logical_date"] == date), None)
        link = {"itemtype": "task", "itemname": task["name"], "laui": task["laui"]}
        job = {"name": task["name"], "url": f"/path?{urlencode(link)}"}
        if run:
            job |= {
                "state": STATES.get(run["state"], "failed"),
                "start": run["start"],
                "end": _end(run),
                "error": run["error"],
            }
        elif _reached(task, date):
            job["state"] = "running" if task.get("state") == "running" else "pending"
        else:
            # Added to the workflow after this run.
            continue
        jobs.append((job, run and run["commit"]))
    return jobs


def _reached(task: dict[str, Any], date: str) -> bool:
    """Whether the task still has this date ahead of it."""
    at = task.get("logical_date")
    return bool(at) and _time(at) <= _time(date)


def _run(tasks: list[dict[str, Any]], date: str, url: str) -> dict[str, Any]:
    found = _jobs(tasks, date)
    state = _state(found)
    starts = [job["start"] for job, _ in found if job.get("start")]
    ends = [job["end"] for job, _ in found if job.get("end")]
    commits = Counter(commit for _, commit in found if commit)
    return {
        "id": date,
        "commit": commits.most_common(1)[0][0] if commits else None,
        "state": state,
        "start": min(starts, key=_time, default=None),
        "end": max(ends, key=_time, default=None) if state not in ("running", "pending") else None,
        "url": url,
    }


def _state(found: list[tuple[dict[str, Any], str | None]]) -> str:
    states = {job["state"] for job, _ in found}
    if "running" in states:
        return "running"
    if "failed" in states:
        # The tasks after it stay where they are until it succeeds.
        return "failed"
    if "pending" in states:
        return "running"
    return "cancelled" if "cancelled" in states else "succeeded"


def _end(run: dict[str, Any]) -> str | None:
    if run["state"] == "running" or run["duration"] is None:
        return None
    end = parse_time(run["start"]).timestamp() + float(run["duration"])
    return datetime.fromtimestamp(end, UTC).isoformat()


def _time(value: Any) -> datetime:
    value = parse_time(value) if isinstance(value, str) else value
    return value if value.tzinfo else value.replace(tzinfo=UTC)
