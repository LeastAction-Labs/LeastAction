# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Keeps a stage's validation tasks the same as the files on its Git branch."""

import copy
import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.git_repo import GitError, GitRepo
from src.core.staging.schedule import ScheduleError, parse_time, previous_run
from src.core.staging.stage import Stage, load_connection, load_project, load_stage
from src.core.staging.task_file import TaskFile, TaskFileError, parse_task_file, task_files

BUSY_STATES = {"running", "queued_for_connection", "queued_in_redis"}
ACTION_KINDS = ("pre_actions", "running_actions", "post_actions")
KEEP_SYNCS = 50
# Progress is saved after every batch, so a check that is cut off goes on where it was.
BATCH = 100
WORKERS = 4
MAX_CHECKS = 100


class MonitorError(Exception):
    """The branch could not be checked. Tasks were not changed."""


def run_monitor(
    catalog: CatalogClient,
    project_laui: str,
    stage_name: str,
    task: dict[str, Any] | None = None,
    log: Callable[[str], None] = lambda _: None,
    open_repo: Callable[..., GitRepo] = GitRepo,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    project = load_project(catalog, project_laui)
    stage = load_stage(catalog, project, stage_name)
    if not stage.config or not stage.monitor_folder:
        raise MonitorError(f"Start the {stage_name} stage on the project's Git tab first")

    state = load_state(catalog, stage)
    if _is_catching_up(task or {}, state, now):
        return {"message": "Checked less than a minute ago", "checks": []}

    try:
        with open_repo(
            stage.git["repo_url"],
            [stage.git["branch"]],
            connection=load_connection(catalog, stage, stage.git["connection"]),
            depth=1,
            with_files=True,
            timeout=60,
        ) as repo:
            head = repo.head(stage.git["branch"])
            files = task_files(repo.files(stage.git["branch"], stage.git.get("folder_path", "")))
            state = sync(
                catalog,
                stage,
                state,
                head,
                files,
                repo.read,
                log,
                now,
                download=repo.download,
                save=lambda part: save_files(catalog, stage, part),
            )
    except (GitError, CatalogError, KeyError) as e:
        message = f"Setting {e} is missing" if isinstance(e, KeyError) else str(e)
        state["last_error"] = message
        state["last_checked_at"] = now.isoformat()
        save_state(catalog, stage, state)
        raise MonitorError(message) from e

    save_state(catalog, stage, state)
    return summary(state)


def _is_catching_up(task: dict[str, Any], state: dict[str, Any], now: datetime) -> bool:
    """After the scheduler was stopped, every missed 5-minute slot runs. One check is enough."""
    due, checked = task.get("next_run_date"), state.get("last_checked_at")
    if not due or not checked or state.get("last_error"):
        return False
    due = parse_time(due) if isinstance(due, str) else due
    due = due if due.tzinfo else due.replace(tzinfo=UTC)
    return now - due > timedelta(minutes=10) and now - parse_time(checked) < timedelta(minutes=1)


def load_state(catalog: CatalogClient, stage: Stage) -> dict[str, Any]:
    content: dict[str, Any] = {}
    if stage.monitor_folder:
        for name in (stage.names.state_config, stage.names.files_config):
            item = catalog.child("config", stage.monitor_folder, name)
            content |= (catalog.get(item["laui"]).get("content") or {}) if item else {}
    return {"files": {}, "removed": [], "syncs": [], **content}


def save_state(catalog: CatalogClient, stage: Stage, state: dict[str, Any]) -> None:
    """Saved on every check, so it leaves out the files, which can be thousands."""
    small = {key: value for key, value in state.items() if key not in ("files", "removed")}
    _save_config(catalog, stage, stage.names.state_config, small)


def save_files(catalog: CatalogClient, stage: Stage, state: dict[str, Any]) -> None:
    _save_config(
        catalog,
        stage,
        stage.names.files_config,
        {"files": state["files"], "removed": state["removed"]},
    )


def _save_config(catalog: CatalogClient, stage: Stage, name: str, content: dict[str, Any]) -> None:
    catalog.save(
        {
            "item_type": "config",
            "name": name,
            "description": "Written by the Git monitor. Do not edit.",
            "config_type": "system",
            "content": content,
            "parent_laui": stage.monitor_folder,
            "project_laui": stage.project["laui"],
            "account_laui": stage.project["account_laui"],
        }
    )


class Names:
    """Finds operators, connections and actions. Most files use the same few."""

    def __init__(self, catalog: CatalogClient, project_laui: str):
        self.catalog = catalog
        self.project_laui = project_laui
        self._found: dict[tuple[str, str], str | CatalogError] = {}

    def find(self, item_type: str, name: str) -> str:
        key = (item_type, name)
        if key not in self._found:
            try:
                item = self.catalog.find_named(item_type, name, self.project_laui)
                self._found[key] = item["laui"]
            except CatalogError as e:
                self._found[key] = e
        found = self._found[key]
        if isinstance(found, CatalogError):
            raise found
        return found


def sync(
    catalog: CatalogClient,
    stage: Stage,
    state: dict[str, Any],
    head: str,
    files: dict[str, str],
    read: Callable[[str], str],
    log: Callable[[str], None],
    now: datetime,
    download: Callable[[list[str]], None] = lambda _: None,
    save: Callable[[dict[str, Any]], None] = lambda _: None,
) -> dict[str, Any]:
    before_sync, state = state, copy.deepcopy(state)
    settings = hashlib.sha256(json.dumps(stage.config, sort_keys=True).encode()).hexdigest()[:16]
    known: dict[str, dict[str, Any]] = before_sync["files"]
    result: dict[str, dict[str, Any]] = {}
    names: dict[str, str] = {}
    changed = []

    for path in sorted(files):
        before = known.get(path, {})
        unchanged = (
            before.get("version") == files[path]
            and before.get("settings") == settings
            and not before.get("error")
            and not before.get("pending")
        )
        if unchanged:
            result[path] = before
            if before.get("task"):
                names[before["task"]] = path
        else:
            changed.append(path)

    lookup = Names(catalog, stage.project["laui"])

    def save_one(job: tuple[dict[str, Any], TaskFile]) -> None:
        entry, parsed = job
        try:
            task_laui, busy = save_task(catalog, stage, parsed, now, lookup)
            entry.update(task=parsed.name, task_laui=task_laui)
            if busy:
                entry["pending"] = True
                log(f"{parsed.name} is running; it is updated on the next check")
            else:
                log(f"Synced {parsed.name} from {parsed.path}")
        except (TaskFileError, CatalogError, ScheduleError) as e:
            entry["error"] = str(e)
            log(f"{parsed.path}: {e}")

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for start in range(0, len(changed), BATCH):
            batch = changed[start : start + BATCH]
            download([blob for path in batch for blob in files[path].split(":") if blob])
            jobs = []
            for path in batch:
                version, before = files[path], known.get(path, {})
                entry = {
                    "version": version,
                    "settings": settings,
                    "commit": before["commit"] if before.get("version") == version else head,
                    "task": before.get("task"),
                    "task_laui": before.get("task_laui"),
                }
                result[path] = entry
                try:
                    parsed = parse_task_file(path, version, read)
                    if stage.names.stage not in parsed.stages:
                        entry.update(task=None, task_laui=None, skipped=True)
                        continue
                    if parsed.name in names:
                        raise TaskFileError(
                            f"'{names[parsed.name]}' already defines the task '{parsed.name}'"
                        )
                    names[parsed.name] = path
                    if len(parsed.stages) == 1:
                        entry["stages"] = parsed.stages
                    jobs.append((entry, parsed))
                except TaskFileError as e:
                    entry["error"] = str(e)
                    log(f"{path}: {e}")
            list(pool.map(save_one, jobs))
            if start + BATCH < len(changed):
                # Files that are not done yet keep what was known about them.
                save({"files": {**known, **result}, "removed": state["removed"]})

    _track_removed(state, known, result, head, now)
    state["files"] = result
    if result != known or state["removed"] != before_sync["removed"]:
        save(state)
    state.pop("settings_id", None)
    state["head"] = head
    state["last_checked_at"] = now.isoformat()
    state["last_error"] = None
    pending = any(entry.get("pending") for entry in result.values())
    if not pending and (not state["syncs"] or state["syncs"][-1]["commit"] != head):
        state["syncs"] = [*state["syncs"], {"commit": head, "at": now.isoformat()}][-KEEP_SYNCS:]
    return state


def _track_removed(state, known, result, head, now) -> None:
    """List tasks whose file is gone. The task itself stays: deleting it would lose its history."""
    current = {entry["task"] for entry in result.values() if entry.get("task")}
    removed = {entry["task"]: entry for entry in state["removed"]}
    for path, entry in known.items():
        if entry.get("task") and entry["task"] not in current:
            removed.setdefault(
                entry["task"],
                {
                    "task": entry["task"],
                    "task_laui": entry.get("task_laui"),
                    "path": path,
                    "commit": head,
                    "at": now.isoformat(),
                },
            )
    state["removed"] = [entry for name, entry in removed.items() if name not in current]


def save_task(
    catalog: CatalogClient, stage: Stage, file: TaskFile, now: datetime, lookup: Names
) -> tuple[str | None, bool]:
    """Create or update the task. Returns its laui and whether it is busy and was left alone."""
    partition = stage.names.stage
    existing = catalog.find_task(file.name, stage.project, partition)
    if existing:
        if existing.get("deleted_at"):
            raise TaskFileError(
                f"The task '{file.name}' is in the trash; restore it or delete it permanently"
            )
        if str(existing.get("parent_laui")) != stage.validations_folder:
            raise TaskFileError(
                f"A task '{file.name}' for {partition} already exists in another folder"
            )
        if existing.get("state") in BUSY_STATES:
            return existing["laui"], True

    project_laui = stage.project["laui"]
    meta = file.meta
    frequency = str(meta.get("frequency") or stage.config.get("schedule") or "")
    if not frequency:
        raise TaskFileError('The header needs a "frequency": the stage has no schedule')
    if frequency.upper() == "ADHOC":
        frequency = "ADHOC"

    def connection(name: str) -> str:
        return lookup.find("connection", stage.connection_name(name))

    body: dict[str, Any] = {
        "item_type": "task",
        "name": file.name,
        "partition": partition,
        "project_laui": project_laui,
        "account_laui": stage.project["account_laui"],
        "parent_laui": stage.validations_folder,
        "operator_laui": lookup.find("operator", meta["operator_name"]),
        "connection_laui": connection(meta["connection_name"]),
        "frequency": frequency,
        "payload": file.payload,
        "actions": {
            "create_actions": [],
            **{
                kind: [
                    _action(lookup, action, connection)
                    for action in (meta.get("actions") or {}).get(kind, [])
                ]
                for kind in ACTION_KINDS
            },
        },
    }
    for key in ("description", "end_date", "total_retries", "retry_interval", "priority"):
        if meta.get(key) is not None:
            body[key] = meta[key]
    config_names = meta.get("config_name") or []
    body["attached_config_lauis"] = [
        lookup.find("config", name)
        for name in ([config_names] if isinstance(config_names, str) else config_names)
    ]
    if frequency != "ADHOC":
        if meta.get("start_date"):
            body["start_date"] = meta["start_date"]
        elif existing and existing.get("start_date"):
            # The API asks for it on every save. The task's next date does not change.
            body["start_date"] = existing["start_date"]
        else:
            # The latest slot, so a new validation can check today's run at once.
            body["start_date"] = previous_run(frequency, now).isoformat()
    return catalog.save(body), False


def _action(lookup: Names, action, connection) -> dict[str, Any]:
    if not isinstance(action, dict) or not action.get("action_name"):
        raise TaskFileError('Every action needs an "action_name"')
    variables = action.get("action_variables") or {}
    if not isinstance(variables, dict):
        raise TaskFileError(f"action_variables of '{action['action_name']}' must be an object")
    built = {
        "laui": lookup.find("action", action["action_name"]),
        "action_variables": copy.deepcopy(variables),
    }
    if action.get("connection_name"):
        built["connection_laui"] = connection(action["connection_name"])
    if action.get("sla") is not None:
        built["sla"] = action["sla"]
    return built


def summary(state: dict[str, Any]) -> dict[str, Any]:
    checks = []
    for path, entry in state["files"].items():
        if entry.get("skipped"):
            continue
        failed, pending = entry.get("error"), entry.get("pending")
        checks.append(
            {
                "name": entry.get("task") or path,
                "status": "failed" if failed else "warning" if pending else "passed",
                "value": failed or ("Running; updated later" if pending else "Synced"),
            }
        )
    good = sum(check["status"] == "passed" for check in checks)
    # Problems first. The output is logged on every check, so it stays short.
    checks.sort(key=lambda check: ("failed", "warning", "passed").index(check["status"]))
    return {
        "message": f"{good} of {len(checks)} validations synced at {state['head'][:7]}",
        "checks": checks[:MAX_CHECKS],
    }
