# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""What the Git tab shows: numbers per commit, and the validations behind them.

Everything is read with the permissions of the person who looks at the page.
"""

from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.common.config import Config
from src.core.staging.cache import cached
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.git_status import git_history
from src.core.staging.monitor import load_state
from src.core.staging.results import VALIDATION_STATES, History, Jobs, StageData, StageResults
from src.core.staging.schedule import parse_time
from src.core.staging.stage import (
    STAGES,
    Stage,
    find_run_details,
    find_run_status,
    load_project,
    load_stage,
)
from src.core.staging.task_history import TASK_FIELDS, histories, task_runs

STEP_ACTION = "LeastActionCheckRunStep"
MAX_PAGE = 100
MAX_ERRORS = 50
RUNS_PER_TASK = 30
# A page call ends after 20 seconds. A slow service must not take the rest of the page with it.
SERVICE_SECONDS = 8
VALIDATION_FIELDS = [*TASK_FIELDS, "frequency", "actions", "next_run_date", "logical_date"]


class Reader:
    """Reads one project for one person."""

    def __init__(
        self,
        catalog: CatalogClient,
        project_laui: str,
        user: str,
        fresh: bool = False,
        logs_dir: Path | None = None,
        wait: float = 2,
    ):
        self.catalog = catalog
        self.project = load_project(catalog, project_laui)
        self.user = user
        self.fresh = fresh
        self.logs_dir = logs_dir or Config().logs_dir
        self.wait = wait

    def git(self) -> dict[str, Any]:
        return git_history(self.catalog, self.project, self.user, fresh=self.fresh)

    def stage(self, name: str) -> "StageReader":
        return StageReader(self, name)


class StageReader:
    def __init__(self, reader: Reader, name: str):
        self.reader = reader
        self.catalog = reader.catalog
        self.stage: Stage = load_stage(reader.catalog, reader.project, name)
        self.name = name
        self.run_error: str | None = None
        self.schedule: dict[str, Any] | None = None
        self.details_request: dict[str, Any] | None = None
        self.monitor: dict[str, Any] | None = None
        self.state: dict[str, Any] = {"files": {}, "removed": [], "syncs": []}
        self.data = StageData()
        self._jobs: dict[str, Jobs] = {}
        if not self.stage.config:
            return
        with ThreadPoolExecutor(max_workers=4) as pool:
            state = pool.submit(load_state, self.catalog, self.stage)
            runs = pool.submit(self._read_runs)
            monitor = pool.submit(self._read_monitor)
            tasks = pool.submit(self._read_tasks)
            self.state, self.monitor = state.result(), monitor.result()
            runs.result()
            self.data.validations = self._validations(tasks.result())
        self.data.syncs = self.state["syncs"]
        self.data.file_errors = [
            {"path": path, "error": entry["error"], "commit": entry.get("commit")}
            for path, entry in self.state["files"].items()
            if entry.get("error")
        ]
        self.data.jobs_of = lambda run: self._jobs.get(run["id"]) or Jobs()

    def _read_monitor(self) -> dict[str, Any] | None:
        if not self.stage.monitor_folder:
            return None
        tasks = self.catalog.search(
            "task",
            include=["state"],
            parent_laui=self.stage.monitor_folder,
            name=self.stage.names.monitor_task,
        )
        return tasks[0] if tasks else None

    def _read_tasks(self) -> list[dict[str, Any]]:
        # Only tasks the user may view come back, so only their history is read.
        tasks = self.catalog.search(
            "task", include=VALIDATION_FIELDS, parent_laui=self.stage.validations_folder
        )
        runs = histories(
            self.reader.logs_dir, str(self.stage.validations_folder), tasks, RUNS_PER_TASK
        )
        return [{**task, "runs": runs[task["laui"]]} for task in tasks]

    def _validations(self, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_task = {
            entry["task"]: {**entry, "path": path}
            for path, entry in self.state["files"].items()
            if entry.get("task")
        }
        removed = {entry["task"] for entry in self.state["removed"]}
        found = []
        for task in tasks:
            entry = by_task.get(task["name"], {})
            found.append(
                {
                    "task_laui": task["laui"],
                    "name": task["name"],
                    "step": step_of(task),
                    "path": entry.get("path"),
                    "commit": entry.get("commit"),
                    "sync_error": entry.get("error"),
                    "pending": bool(entry.get("pending")),
                    "removed": task["name"] in removed,
                    "stages": entry.get("stages"),
                    "state": task.get("state"),
                    "frequency": task.get("frequency"),
                    "rerun_date": rerun_date(task),
                    "runs": task["runs"],
                }
            )
        return sorted(found, key=lambda v: v["name"])

    # --- Runs

    def _read_runs(self) -> None:
        settings, project = self.stage.run_status, self.stage.project["laui"]
        if not settings.get("action"):
            return
        self.data.has_runs = True
        try:
            request = find_run_status(self.catalog, settings, project)
            found = cached(
                f"runs/{self.reader.user}/{project}/{self.name}/{request}",
                lambda: self.catalog.run_sync_action(request, SERVICE_SECONDS),
                0 if self.reader.fresh else 10,
            )
            self.data.runs, self.data.runs_known = found["runs"], True
            self.data.released, self.schedule = found["released_commit"], found["schedule"]
            self.details_request = find_run_details(self.catalog, settings, project)
        except CatalogError as e:
            self.run_error = str(e)

    def load_jobs(self, runs: list[dict[str, Any]]) -> None:
        """Reads the jobs of these runs from LeastAction's copies, a few at a time."""
        wanted = [run for run in {run["id"]: run for run in runs}.values()]
        wanted = [run for run in wanted if run["id"] not in self._jobs]
        with ThreadPoolExecutor(max_workers=6) as pool:
            for run, jobs in zip(wanted, pool.map(self._read_jobs, wanted), strict=True):
                self._jobs[run["id"]] = jobs
                if jobs.error:
                    self.run_error = self.run_error or jobs.error

    def _read_jobs(self, run: dict[str, Any]) -> Jobs:
        if not self.details_request:
            return Jobs(complete=True, error=self.run_error)
        try:
            return read_jobs(self.catalog, self.details_request, run, self.reader.wait)
        except CatalogError as e:
            return Jobs(complete=True, error=str(e))

    def results(self, history: History, shas: list[str]) -> StageResults:
        """Decides which runs the commits need, and reads the jobs of only those."""
        results = StageResults(history, self.data)
        if any(not run["scheduled"] for run in results.runs):
            self.load_jobs(results.runs)
        runs = [run for run in (results.find_run(sha) for sha in shas) if run]
        self.load_jobs([*runs, *filter(None, (results.next_run(run) for run in runs))])
        return results

    # --- What the page gets

    def summary(self) -> dict[str, Any]:
        steps = Counter(v["step"] for v in self.data.validations if v["step"] and not v["removed"])
        monitor = self.monitor
        return {
            "started": monitor is not None,
            "settings": {
                "config_laui": self.stage.config_laui,
                "branch": self.stage.git.get("branch"),
                "repo_url": self.stage.git.get("repo_url"),
                "folder_path": self.stage.git.get("folder_path"),
            }
            if self.stage.config
            else None,
            "monitor": {
                "task_laui": monitor["laui"],
                "state": monitor.get("state"),
                "head": self.state.get("head"),
                "last_checked_at": self.state.get("last_checked_at"),
                "last_error": self.state.get("last_error"),
                "file_errors": self.data.file_errors[:MAX_ERRORS],
                "file_error_count": len(self.data.file_errors),
            }
            if monitor
            else None,
            "has_runs": self.data.has_runs,
            "runs": StageResults(History({}), self.data).runs,
            "run_error": self.run_error,
            "schedule": self.schedule,
            # The page asks for the jobs of a run with this request and a run_id.
            "details_request": self.details_request,
            "validations_by_job": dict(steps),
            "validation_count": sum(not v["removed"] for v in self.data.validations),
        }


_JOBS: OrderedDict[str, tuple[str, dict[str, list[Any]]]] = OrderedDict()


def read_jobs(
    catalog: CatalogClient, request: dict[str, Any], run: dict[str, Any], wait: float
) -> Jobs:
    """All jobs of a run. The API checks the access each time, but only sends a changed list."""
    variables = {**request["action_variables"], "run_id": run["id"]}
    key = f"{request['item_laui']}/{request['connection_laui']}/{sorted(variables.items())}"
    known, index = _JOBS.get(key, (None, {}))
    found = catalog.run_sync_action(
        {
            **request,
            "action_variables": variables,
            "view": {
                "limit": 0,
                "index": True,
                "known": known,
                "wait": wait,
                "ended": run["end"],
            },
        },
        SERVICE_SECONDS,
    )
    if "index" in found:
        index = found["index"]
        _JOBS[key] = (found["copy"], index)
        while len(_JOBS) > 24:
            _JOBS.popitem(last=False)
    if not found["complete"] and found["error"]:
        raise CatalogError(found["error"])
    return Jobs(found["complete"], found["total"], found["counts"], index)


def step_of(task: dict[str, Any]) -> str | None:
    for action in (task.get("actions") or {}).get("pre_actions") or []:
        if action.get("name") == STEP_ACTION:
            return (action.get("action_variables") or {}).get("step")
    return None


def rerun_date(task: dict[str, Any]) -> str | None:
    """A finished task already points at its next date, so a rerun must name the last one."""
    last = task["runs"][0]["logical_date"] if task["runs"] else None
    return last if task.get("state") == "success" else None


def scheduler_running(project: dict[str, Any], now: datetime | None = None) -> bool:
    metadata = project.get("folder_metadata") or {}
    heartbeat = metadata.get("latest_heartbeat")
    if not heartbeat or str(metadata.get("cron_status", "")).upper() not in ("RUNNING", "STARTED"):
        return False
    heartbeat = parse_time(heartbeat) if isinstance(heartbeat, str) else heartbeat
    return (now or datetime.now(UTC)) - heartbeat < timedelta(minutes=2)


def validation_status(reader: Reader, limit: int = 20) -> dict[str, Any]:
    """The settings of both stages, and the numbers of every listed commit."""
    with ThreadPoolExecutor(max_workers=3) as pool:
        git_ = pool.submit(reader.git)
        stages = dict(zip(STAGES, pool.map(reader.stage, STAGES), strict=True))
        git = git_.result()
    history = History(git["graph"])
    listed = {
        "beta": [commit["sha"] for commit in git["beta"][:limit]],
        "prod": [
            commit["sha"]
            for commit in [*git["beta"][:limit], *git["prod_only"][:limit]]
            if "prod" in commit["branches"]
        ],
    }
    commits: dict[str, dict[str, Any]] = {}
    complete = True
    for name, stage in stages.items():
        results = stage.results(history, listed[name])
        for sha in listed[name]:
            found = results.of_commit(sha)
            complete = complete and found["complete"]
            commits.setdefault(sha, {"beta": None, "prod": None})[name] = found
    return {
        "scheduler_running": scheduler_running(reader.project),
        "stages": {name: stage.summary() for name, stage in stages.items()},
        "commits": commits,
        # False while the jobs of a run are being read for the first time. Ask again soon.
        "complete": complete,
    }


def validation_details(
    reader: Reader,
    stage_name: str,
    commit: str,
    states: list[str] | None = None,
    search: str = "",
    limit: int = 50,
    page_token: str | None = None,
) -> dict[str, Any]:
    """One page of a stage's validations and what they say about one commit."""
    if not 1 <= limit <= MAX_PAGE:
        raise CatalogError(f"limit must be between 1 and {MAX_PAGE}")
    if unknown := set(states or []) - set(VALIDATION_STATES):
        raise CatalogError(f"Unknown states: {', '.join(sorted(unknown))}")
    with ThreadPoolExecutor(max_workers=2) as pool:
        git = pool.submit(reader.git)
        stage = reader.stage(stage_name)
        history = History(git.result()["graph"])
    results = stage.results(history, [commit])
    numbers = results.of_commit(commit)
    run = numbers["run"]
    found = results.validate_all(commit, run)
    words = search.strip().lower()
    if words:
        found = [
            r
            for r in found
            if words in r["validation"]["name"].lower()
            or words in (r["validation"]["step"] or "").lower()
        ]
    counts = Counter(r["state"] for r in found)
    failed = [r for r in found if r["state"] == "failed"]
    if states:
        found = [r for r in found if r["state"] in states]
    found = sorted(
        found, key=lambda r: (VALIDATION_STATES.index(r["state"]), r["validation"]["name"])
    )
    start = int(page_token or 0)
    end = start + limit
    return {
        "complete": numbers["complete"],
        "run": run,
        "included_in": numbers["included_in"],
        "counts": dict(counts),
        "total": len(found),
        # What "Rerun failed" repeats.
        "failed": [
            {key: r["validation"][key] for key in ("task_laui", "rerun_date")}
            for r in failed[:MAX_PAGE]
        ],
        "items": [_row(r) for r in found[start:end]],
        "next_page_token": str(end) if end < len(found) else None,
    }


def _row(result: dict[str, Any]) -> dict[str, Any]:
    validation = {k: v for k, v in result["validation"].items() if k not in ("runs", "removed")}
    return {
        **validation,
        "result": result["state"],
        "reason": result["reason"],
        "run": result["run"],
    }


def past_results(reader: Reader, task_laui: str, limit: int = 20) -> dict[str, Any]:
    """The latest runs of one validation with their checks, for the side panel."""
    # Fails if the user may not view the task.
    task = reader.catalog.get(task_laui)
    if task.get("item_type") != "task":
        raise CatalogError(f"Item {task_laui} is not a task")
    if str(task.get("project_laui")) != reader.project["laui"]:
        raise CatalogError("The task belongs to another project")
    return {"runs": task_runs(reader.logs_dir, task_laui, task, max(1, min(limit, MAX_PAGE)))}
