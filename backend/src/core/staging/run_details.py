# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""What LeastAction knows about a stage: its monitor, validations and their past runs."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.common.config import Config
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.monitor import load_state
from src.core.staging.schedule import parse_time
from src.core.staging.stage import STAGES, Stage, find_run_status, load_project, load_stage

STEP_ACTION = "LeastActionCheckRunStep"
CHECK_STATUSES = {"passed", "warning", "failed", "skipped"}
MAX_TEXT = 2000
MAX_CHECKS = 200
TASK_FIELDS = [
    "state",
    "frequency",
    "partition",
    "actions",
    "next_run_date",
    "logical_date",
    "task_instance_start_date",
    "last_run_session_id",
    "created_at",
]


def read_project(
    catalog: CatalogClient, project_laui: str, max_runs: int = 30, logs_dir: Path | None = None
) -> dict[str, Any]:
    logs_dir = logs_dir or Config().logs_dir
    project = load_project(catalog, project_laui)
    with ThreadPoolExecutor(max_workers=2) as pool:
        stages = pool.map(
            lambda name: read_stage(catalog, project, name, max_runs, logs_dir), STAGES
        )
        return {
            "scheduler_running": scheduler_running(project),
            "stages": dict(zip(STAGES, stages, strict=True)),
        }


def scheduler_running(project: dict[str, Any], now: datetime | None = None) -> bool:
    metadata = project.get("folder_metadata") or {}
    heartbeat = metadata.get("latest_heartbeat")
    if not heartbeat or str(metadata.get("cron_status", "")).upper() not in ("RUNNING", "STARTED"):
        return False
    heartbeat = parse_time(heartbeat) if isinstance(heartbeat, str) else heartbeat
    return (now or datetime.now(UTC)) - heartbeat < timedelta(minutes=2)


def read_stage(
    catalog: CatalogClient, project: dict[str, Any], name: str, max_runs: int, logs_dir: Path
) -> dict[str, Any]:
    stage = load_stage(catalog, project, name)
    if not stage.config:
        return {"started": False, "monitor": None, "validations": [], "settings": None}

    state = load_state(catalog, stage)
    task = None
    if stage.monitor_folder:
        tasks = catalog.search("task", include=TASK_FIELDS, parent_laui=stage.monitor_folder)
        task = next((t for t in tasks if t["name"] == stage.names.monitor_task), None)
    by_task = {
        entry["task"]: {**entry, "path": path}
        for path, entry in state["files"].items()
        if entry.get("task")
    }
    removed = {entry["task"] for entry in state["removed"]}

    validations = []
    # Only tasks the user may view come back, so only their history is read.
    for item in catalog.search("task", include=TASK_FIELDS, parent_laui=stage.validations_folder):
        entry = by_task.get(item["name"], {})
        validations.append(
            {
                "task_laui": item["laui"],
                "name": item["name"],
                "step": _step(item),
                "path": entry.get("path"),
                "commit": entry.get("commit"),
                "sync_error": entry.get("error"),
                "pending": bool(entry.get("pending")),
                "removed": item["name"] in removed,
                "state": item.get("state"),
                "frequency": item.get("frequency"),
                "next_run": item.get("next_run_date"),
                "runs": task_runs(logs_dir, item["laui"], item, max_runs),
            }
        )
    return {
        "started": task is not None,
        "settings": {
            "config_laui": stage.config_laui,
            "branch": stage.git.get("branch"),
            "repo_url": stage.git.get("repo_url"),
            "folder_path": stage.git.get("folder_path"),
            "schedule": stage.config.get("schedule"),
            "run_status": _run_status(catalog, stage),
        },
        "monitor": {
            "task_laui": task["laui"] if task else None,
            "state": task.get("state") if task else None,
            "next_run": task.get("next_run_date") if task else None,
            "head": state.get("head"),
            "last_checked_at": state.get("last_checked_at"),
            "last_error": state.get("last_error"),
            "syncs": state["syncs"],
            "file_errors": [
                {"path": path, "error": entry["error"], "commit": entry.get("commit")}
                for path, entry in state["files"].items()
                if entry.get("error")
            ],
        },
        "validations": sorted(validations, key=lambda v: v["name"]),
    }


def _run_status(catalog: CatalogClient, stage: Stage) -> dict[str, Any] | None:
    """The request with which the page reads this stage's runs, or why it cannot."""
    if not stage.run_status.get("action"):
        return None
    try:
        request = find_run_status(catalog, stage.run_status, stage.project["laui"])
        return {"request": request, "error": None}
    except CatalogError as e:
        return {"request": None, "error": str(e)}


def _step(task: dict[str, Any]) -> str | None:
    for action in (task.get("actions") or {}).get("pre_actions") or []:
        if action.get("name") == STEP_ACTION:
            return (action.get("action_variables") or {}).get("step")
    return None


def task_runs(logs_dir: Path, task_laui: str, task: dict, limit: int) -> list[dict[str, Any]]:
    """The task's latest runs, newest first, from its history logs."""
    folder = logs_dir / "category=TASK_HISTORY" / f"task_laui={task_laui}"
    files = [
        path
        for path in folder.glob("yyyy=*/mm=*/dd=*/*.log")
        if not path.name.startswith("latest_")
    ]
    files.sort(key=lambda path: (*path.parts[-4:-1], path.name), reverse=True)
    runs: dict[str, dict[str, Any]] = {}
    for path in files[:limit]:
        for record in _records(path):
            session = record.get("session_id")
            if session:
                # The last line of a run holds its result.
                runs[f"{session}/{record.get('start_time')}"] = record
    found = [_run(record, task) for record in runs.values()]
    found.sort(key=lambda run: run["start"] or "", reverse=True)
    return found[:limit]


def _records(path: Path) -> list[dict[str, Any]]:
    records = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            record = json.loads(line)
            message = record.get("message")
            record = json.loads(message) if isinstance(message, str) else record
        except (ValueError, AttributeError):
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def _run(record: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    output = record.get("output") or {}
    state = record.get("state")
    if not output and state not in ("success", "error", "fail", "timeout", "cancelled"):
        # Only the first line is there: the run is going on, or it was cut off.
        current = record.get("session_id") == task.get("last_run_session_id")
        state = "running" if current and task.get("state") == "running" else "unknown"
    return {
        "session_id": record.get("session_id"),
        "state": state,
        "start": record.get("start_time"),
        "duration": record.get("duration_seconds"),
        "logical_date": record.get("logical_date"),
        **read_output(output),
    }


def read_output(output: Any) -> dict[str, Any]:
    """The parts of a task's output the page shows. Any operator's output is accepted."""
    empty = {"message": None, "error": None, "checks": [], "report_laui": None, "links": []}
    if not isinstance(output, dict):
        return {**empty, "raw": _text(output)}
    run_output = output.get("run_output")
    run_output = run_output if isinstance(run_output, dict) else {}
    result = run_output.get("result")
    result = result if isinstance(result, dict) else {}
    checks = [
        {
            "name": _text(check.get("name")) or "Check",
            "status": check.get("status") if check.get("status") in CHECK_STATUSES else "skipped",
            "value": _text(check.get("value")),
            "expected": _text(check.get("expected")),
        }
        for check in _dicts(result.get("checks"))[:MAX_CHECKS]
    ]
    links = [
        {"label": _text(link.get("label")) or "Link", "url": link["url"]}
        for link in _dicts(result.get("links"))
        if isinstance(link.get("url"), str) and link["url"].startswith("https://")
    ]
    parsed = {
        "message": _text(result.get("message")),
        "error": _text(run_output.get("error") or output.get("error") or output.get("message")),
        "checks": checks,
        "report_laui": _text(result.get("report_laui")),
        "links": links,
    }
    shown = any(parsed.values())
    return {**parsed, "raw": None if shown or not output else _text(output)}


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= MAX_TEXT else f"{text[:MAX_TEXT]}…"
