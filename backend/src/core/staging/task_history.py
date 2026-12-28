# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Past runs of tasks, from their history logs.

A project can have thousands of validations with many runs each, so the parts the page needs are
kept in one file per folder. A task's logs are only read again after it ran again.
"""

import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
from typing import Any

from src.core.staging.schedule import parse_time

CHECK_STATUSES = {"passed", "warning", "failed", "skipped"}
FINAL_STATES = {"success", "error", "fail", "timeout", "cancelled"}
BUSY_STATES = {"running", "queued_for_connection", "queued_in_redis"}
MAX_TEXT = 2000
SHORT_TEXT = 300
MAX_CHECKS = 200
# What the history needs to know about a task.
TASK_FIELDS = ["state", "last_run_session_id", "last_run_date"]


def histories(
    logs_dir: Path, folder_laui: str, tasks: list[dict[str, Any]], limit: int
) -> dict[str, list[dict[str, Any]]]:
    """{task_laui: its latest runs, newest first}, without checks. Only for the given tasks."""
    path = _cache_folder() / f"{re.sub('[^0-9a-zA-Z]', '_', folder_laui)}_{limit}.json"
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    marks = {
        task["laui"]: "|".join(str(task.get(field)) for field in TASK_FIELDS) for task in tasks
    }
    stale = [
        task
        for task in tasks
        if task.get("state") in BUSY_STATES
        or (known.get(task["laui"]) or {}).get("mark") != marks[task["laui"]]
    ]
    with ThreadPoolExecutor(max_workers=8) as pool:
        read = list(
            pool.map(lambda t: [_short(r) for r in task_runs(logs_dir, t["laui"], t, limit)], stale)
        )
    found = {task["laui"]: known[task["laui"]]["runs"] for task in tasks if task["laui"] in known}
    changed = False
    for task, runs in zip(stale, read, strict=True):
        laui = task["laui"]
        found[laui] = runs
        # The task can be done a moment before its last log line is there.
        settled = task.get("state") not in BUSY_STATES and (
            not task.get("last_run_session_id")
            or (runs and runs[0]["logged"] and _is_last(runs[0], task))
        )
        if settled:
            known[laui] = {"mark": marks[laui], "runs": runs}
            changed = True
    if changed:
        _write(path, known)
    return found


def _is_last(run: dict[str, Any], task: dict[str, Any]) -> bool:
    return run["session_id"] == task["last_run_session_id"]


def _cache_folder() -> Path:
    folder = Path(tempfile.gettempdir()) / "leastaction_task_history"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def _write(path: Path, content: dict[str, Any]) -> None:
    # Replaced in one step, because several processes read it.
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, encoding="utf-8", suffix=".tmp"
    ) as file:
        json.dump(content, file)
    Path(file.name).replace(path)


def _short(run: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in run.items() if key not in ("checks", "links", "raw")}
    for key in ("message", "error"):
        short[key] = short[key][:SHORT_TEXT] if short[key] else None
    return short


def task_runs(logs_dir: Path, task_laui: str, task: dict, limit: int) -> list[dict[str, Any]]:
    """The task's latest runs, newest first, with everything the page can show."""
    folder = logs_dir / "category=TASK_HISTORY" / f"task_laui={task_laui}"
    runs: dict[str, dict[str, Any]] = {}
    for path in islice(_files(folder), limit):
        for record in _records(path):
            session = record.get("session_id")
            if session:
                # The last line of a run holds its result.
                runs[f"{session}/{record.get('start_time')}"] = record
    found = [_run(record) for record in runs.values()]
    found.sort(key=lambda run: run["start"] or "", reverse=True)
    if found and not found[0]["logged"] and task.get("state") in {"running", *FINAL_STATES}:
        # The run is going on, or its last line is about to be written.
        found[0]["state"] = task["state"]
    return found[:limit]


def _files(folder: Path, depth: int = 3):
    """Newest first, without listing older days than needed."""
    try:
        names = sorted(folder.iterdir(), key=lambda path: path.name, reverse=True)
    except OSError:
        return
    for path in names:
        if depth:
            yield from _files(path, depth - 1)
        elif path.suffix == ".log" and not path.name.startswith("latest_"):
            yield path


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


def _run(record: dict[str, Any]) -> dict[str, Any]:
    output = record.get("output") or {}
    # Without a last line the run was cut off, or it is still going on.
    logged = bool(output) or record.get("state") in FINAL_STATES
    return {
        "session_id": record.get("session_id"),
        "state": record.get("state") if logged else "unknown",
        "logged": logged,
        "start": _time(record.get("start_time")),
        "duration": record.get("duration_seconds"),
        "logical_date": _time(record.get("logical_date")),
        **read_output(output),
    }


def _time(value: Any) -> str | None:
    """Logs hold UTC times without a time zone; the page and the formats need one."""
    try:
        return parse_time(value).isoformat() if value else None
    except (ValueError, AttributeError):
        return None


def read_output(output: Any) -> dict[str, Any]:
    """The parts of a task's output the page shows. Any operator's output is accepted."""
    empty = {
        "message": None,
        "error": None,
        "checks": [],
        "report_laui": None,
        "links": [],
        "commit": None,
    }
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
    commit = result.get("commit") or run_output.get("commit")
    return {
        **parsed,
        "commit": commit if re.fullmatch("[0-9a-f]{40}", str(commit)) else None,
        "raw": None if shown or not output else _text(output),
    }


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= MAX_TEXT else f"{text[:MAX_TEXT]}…"
