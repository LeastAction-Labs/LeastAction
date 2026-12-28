# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""MCP tools that read what a project's Git tab shows.

``run_action`` sends an action to a worker and only reports whether it worked. These tools run the
page's own actions in the API and return their data, so an agent and the page always agree. They
only read, so unlike ``run_action`` they need no approval.
"""

import asyncio
from collections.abc import Callable
from typing import Any, Literal

from fastmcp import FastMCP

from src.core.mcp.api_client import mcp_api

STAGING_MCP_TOOLS = [
    "get_git_staging_status",
    "get_git_staging_validations",
    "get_git_staging_jobs",
]

Stage = Literal["beta", "prod"]


async def _find_action(name: str, project_laui: str) -> str:
    """The project's own copy of an action if it has one, otherwise the installed one."""
    found = await mcp_api(
        "POST",
        "catalog/search",
        json={
            "item_filter": {"item_type": "action", "name": name},
            "projection": {"include": ["name", "project_laui"]},
            "pagination": {"page": 1, "per_page": 50, "sort_order": "asc"},
        },
    )
    if found.get("error"):
        raise ValueError(found["error"])
    items = [item for item in found.get("items") or [] if item.get("name") == name]
    items.sort(key=lambda item: str(item.get("project_laui")) != project_laui)
    if not items:
        raise ValueError(f"The action {name} is not installed, or you may not view it.")
    return items[0]["laui"]


async def _run_sync(request: dict[str, Any]) -> dict[str, Any]:
    answer = await mcp_api("POST", "action/sync", json=request)
    if answer.get("error"):
        raise ValueError(answer["error"])
    return answer["result"]


async def _run_named(name: str, project_laui: str, **variables: Any) -> dict[str, Any]:
    return await _run_sync(
        {
            "item_laui": await _find_action(name, project_laui),
            "action_variables": {"project_laui": project_laui, **variables},
        }
    )


async def _read(project_laui: str, limit: int, fresh: bool = False) -> tuple[dict, dict]:
    options = {"limit": limit, "fresh": fresh}
    git, status = await asyncio.gather(
        _run_named("LeastActionGitStatus", project_laui, **options),
        _run_named("LeastActionGitValidationStatus", project_laui, **options),
    )
    return git, status


def _commits(git: dict[str, Any]) -> list[dict[str, Any]]:
    return [*(git.get("beta") or []), *(git.get("prod_only") or [])]


def _stage_summary(stage: dict[str, Any]) -> dict[str, Any]:
    if not stage["started"]:
        return {"started": False}
    keys = ("settings", "monitor", "run_error", "schedule", "validation_count", "runs")
    return {"started": True, **{key: stage.get(key) for key in keys}}


def _commit_result(result: dict[str, Any] | None) -> dict[str, Any] | None:
    if result is None:
        return None
    run = result.get("run") or {}
    return {
        "status": result["status"],
        "run_id": run.get("id"),
        "run_state": run.get("state"),
        "included_in": result.get("included_in"),
        "jobs": (result.get("jobs") or {}).get("counts"),
        "validations": (result.get("validations") or {}).get("counts"),
    }


def _pick_commit(git: dict, status: dict, stage: str, commit: str) -> str:
    """A full commit id from the start of one, or the latest commit that ran, as on the page."""
    commits = [c["sha"] for c in _commits(git) if stage in c["branches"]]
    if commit:
        found = [sha for sha in commits if sha.startswith(commit.lower())]
        if len(found) == 1:
            return found[0]
        if len(commit) == 40:
            return commit
        problem = "matches more than one commit" if found else "is not among the latest commits"
        raise ValueError(f"{commit} {problem} of {stage}. Pass the full 40-character id.")
    if not commits:
        raise ValueError(git.get("error") or f"{stage} has no commits.")
    results = status["commits"]
    ran = [sha for sha in commits if ((results.get(sha) or {}).get(stage) or {}).get("run")]
    return (ran or commits)[0]


def register_staging_tools(
    mcp: FastMCP, all_tools: list[str], check_access: Callable[[str], dict | None]
) -> None:
    """Define the tools on ``mcp`` and add their names to ``all_tools``."""
    all_tools.extend(name for name in STAGING_MCP_TOOLS if name not in all_tools)

    @mcp.tool()
    async def get_git_staging_status(
        project_laui: str, limit: int = 10, fresh: bool = False
    ) -> dict:
        """What the Git tab of a project shows: did the pipeline run each commit, and did the
        validations pass after that run, in beta and in prod. Start here for any question about
        staging, releases, "is my commit validated" or "is beta ready for prod". Only reads.

        project_laui: the folder.project item.
        limit: how many of the newest commits (1 to 50).
        fresh: ask Git and the pipeline's service again instead of using an answer from a few
            seconds ago.

        Returns `scheduler_running`; `stages` (beta and prod: settings, monitor, schedule, latest
        runs, `run_error`); and `commits`, newest first. For each stage a commit has a `status`:
        not_compiled, waiting, running, counting, in_progress, failed, validated, no_validations or
        unknown; null means the commit is not on that branch. `included_in` names the later commit
        whose run covered it. If `complete` is false, jobs are still being counted: ask again after
        a few seconds. Next: get_git_staging_validations for the reason of a failure, or
        get_git_staging_jobs for the jobs of a run.
        """
        if err := check_access("get_git_staging_status"):
            return err
        try:
            git, status = await _read(project_laui, max(1, min(limit, 50)), fresh)
        except ValueError as e:
            return {"error": str(e)}
        return {
            "git_error": git.get("error"),
            "scheduler_running": status["scheduler_running"],
            "complete": status["complete"],
            "stages": {name: _stage_summary(stage) for name, stage in status["stages"].items()},
            "commits": [
                {
                    **{key: commit[key] for key in ("sha", "subject", "author", "date")},
                    **{
                        stage: _commit_result(
                            (status["commits"].get(commit["sha"]) or {}).get(stage)
                        )
                        for stage in ("beta", "prod")
                    },
                }
                for commit in _commits(git)
            ],
            "more_commits": bool(git.get("more")),
        }

    @mcp.tool()
    async def get_git_staging_validations(
        project_laui: str,
        stage: Stage = "beta",
        commit: str = "",
        states: list[Literal["failed", "blocked", "running", "waiting", "passed"]] | None = None,
        search: str = "",
        limit: int = 25,
        page_token: str | None = None,
        task_laui: str | None = None,
    ) -> dict:
        """The validations of one commit in a stage, problems first, and why each did or did not
        pass. Only reads.

        commit: full id or its first characters. Leave it out for the latest commit that ran.
        states: only these.
        search: part of the name of the validation or of the job it waits for.
        limit: 1 to 100. page_token: `next_page_token` of the previous page.
        task_laui: instead of a commit, the past results of this one validation, each with its
            checks (name, status, value, expected). Use it to explain a failure.

        Each item has `result`, `reason`, `task_laui`, `step` (the job it waits for), `path` (its
        file in Git) and `run`, the run that counts for the commit, with a `session_id` for
        get_task_logs. A validation whose job failed is blocked: fix the job, not the validation.
        """
        if err := check_access("get_git_staging_validations"):
            return err
        name = "LeastActionGitValidationDetails"
        limit = max(1, min(limit, 100))
        try:
            if task_laui:
                return await _run_named(name, project_laui, task_laui=task_laui, limit=limit)
            sha = _pick_commit(*await _read(project_laui, 50), stage, commit)
            found = await _run_named(
                name,
                project_laui,
                stage=stage,
                commit=sha,
                states=states or [],
                search=search,
                limit=limit,
                page_token=page_token,
            )
        except ValueError as e:
            return {"error": str(e)}
        # `failed` repeats failed items for the page's Rerun button.
        return {"stage": stage, "commit": sha, **{k: v for k, v in found.items() if k != "failed"}}

    @mcp.tool()
    async def get_git_staging_jobs(
        project_laui: str,
        stage: Stage = "beta",
        run_id: str = "",
        states: list[Literal["failed", "cancelled", "running", "pending", "skipped", "succeeded"]]
        | None = None,
        search: str = "",
        limit: int = 25,
        page_token: str | None = None,
    ) -> dict:
        """The jobs (tables, dbt models, Airflow tasks) of one pipeline run of a stage, problems
        first, with their errors. Works for every service that the stage's settings name. Only reads.

        run_id: from get_git_staging_status. Leave it out for the latest run.
        states: only these. search: part of a job's name.
        limit: 1 to 100. page_token: `next_page_token` of the previous page.

        A job's `name` is what a validation uses as `step`. If `complete` is false, the jobs are
        being read for the first time: ask again after a few seconds.
        """
        if err := check_access("get_git_staging_jobs"):
            return err
        try:
            status = await _run_named("LeastActionGitValidationStatus", project_laui, limit=1)
            details = status["stages"][stage]
            runs, request = details.get("runs") or [], details.get("details_request")
            if details.get("run_error"):
                raise ValueError(details["run_error"])
            if not request:
                raise ValueError(f"The settings of {stage} name no action that reports runs.")
            run = next((r for r in runs if not run_id or r["id"] == run_id), None)
            if not run:
                listed = ", ".join(r["id"] for r in runs) or "none"
                raise ValueError(f"No such run. Runs of {stage}: {listed}.")
            found = await _run_sync(
                {
                    **request,
                    "action_variables": {**request["action_variables"], "run_id": run["id"]},
                    "view": {
                        "states": states or [],
                        "search": search,
                        "limit": max(1, min(limit, 100)),
                        "page_token": page_token,
                        "ended": run["end"],
                    },
                }
            )
        except ValueError as e:
            return {"error": str(e)}
        return {"stage": stage, "run": run, **found}
