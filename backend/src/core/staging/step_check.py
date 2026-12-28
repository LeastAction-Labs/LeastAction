# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Tells a waiting validation whether its step is done in the latest scheduled run."""

import hashlib
import json
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.schedule import parse_time
from src.core.staging.stage import find_run_status, load_project, load_stage


def check_step(
    catalog: CatalogClient, action_object: dict[str, Any], step: str
) -> tuple[bool, str]:
    task = action_object.get("task") or {}
    since = task.get("logical_date")
    if not since:
        raise CatalogError("The task has no logical_date")
    since = parse_time(since) if isinstance(since, str) else since
    project_laui, stage = str(task.get("project_laui")), str(task.get("partition"))

    def read() -> dict[str, Any]:
        found = load_stage(catalog, load_project(catalog, project_laui), stage)
        if not found.run_status.get("action"):
            raise CatalogError(f"The {stage} stage has no run_status action")
        return catalog.run_sync_action(find_run_status(catalog, found.run_status, project_laui))

    # Results are only shared between tasks of the same person.
    return step_status(
        cached(f"{action_object.get('user_laui')}/{project_laui}/{stage}", read), step, since
    )


def step_status(status: dict[str, Any], step: str, since: datetime) -> tuple[bool, str]:
    since = since if since.tzinfo else since.replace(tzinfo=UTC)
    since -= timedelta(minutes=1)
    runs = [
        r
        for r in status["runs"]
        if r["scheduled"] and r["start"] and parse_time(r["start"]) >= since
    ]
    if not runs:
        return False, "The scheduled run has not started yet"
    found = next((s for s in runs[0]["steps"] if s["name"] == step), None)
    if not found:
        return False, f"{step} is not in the run"
    if found["state"] == "succeeded":
        return True, f"{step} is done"
    if found["state"] in ("failed", "skipped", "cancelled"):
        return False, f"{step} is {found['state']}; waiting for a run that completes it"
    return False, f"{step} is {found['state']}"


def cached(key: str, read, seconds: int = 60) -> dict[str, Any]:
    """The scheduler repeats a waiting task's pre-actions every few seconds, so the tasks on a
    worker share one answer, also when it is an error."""
    import fcntl

    folder = Path(tempfile.gettempdir()) / "leastaction_run_status"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = None
        if not saved or time.time() - saved["at"] > seconds:
            saved = {"at": time.time()}
            try:
                saved["status"] = read()
            except CatalogError as e:
                saved["error"] = str(e)
            path.write_text(json.dumps(saved), encoding="utf-8")
    if saved.get("error"):
        raise CatalogError(saved["error"])
    return saved["status"]
