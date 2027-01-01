# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Creates what a stage needs: folders, settings and the Git monitor task."""

import json
from typing import Any

from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.git_repo import GitError, check_repo_url
from src.core.staging.schedule import ScheduleError, previous_run, to_utc_cron
from src.core.staging.stage import (
    MONITOR_FREQUENCY,
    StageNames,
    find_run_details,
    find_run_status,
    load_project,
    load_stage,
)

MONITOR_OPERATOR = "LeastActionGitMonitor"


class StartError(Exception):
    pass


def start_stage(
    catalog: CatalogClient, project_laui: str, stage: str, settings: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Safe to repeat: existing items are kept, and `settings` only replaces what it names."""
    names = StageNames(stage)
    project = load_project(catalog, project_laui)
    existing = load_stage(catalog, project, stage)
    config = _merge(existing.config or {}, settings or {})
    warnings = _check(catalog, config, project_laui)

    common = {"project_laui": project["laui"], "account_laui": project["account_laui"]}

    def folder(item_type: str, name: str, parent: str) -> str:
        return catalog.ensure(
            {"item_type": item_type, "name": name, "parent_laui": parent, **common}
        )

    asset_folders = catalog.search("folder.asset", parent_laui=project["laui"])
    assets = (
        asset_folders[0]["laui"]
        if asset_folders
        else folder("folder.asset", "asset", project["laui"])
    )
    reports = folder("folder.asset", names.reports_folder, assets)
    validations = folder("folder.workflow", names.validations_folder, project["laui"])
    monitor = folder("folder.workflow", names.monitor_folder, project["laui"])

    config["parameters"] = {
        **(config.get("parameters") or {}),
        "staging": stage,
        "report_folder": reports,
    }
    config_laui = catalog.save(
        {
            "item_type": "config",
            "name": names.stage_config,
            "description": f"Settings of the {stage} stage, shown on the project's Git tab.",
            "config_type": "workflow",
            "content": config,
            "parent_laui": validations,
            **common,
        }
    )

    task = catalog.find_task(names.monitor_task, project, stage)
    if task and task.get("deleted_at"):
        raise StartError(
            f"The task '{names.monitor_task}' is in the trash. "
            "Restore it or delete it permanently, then start again."
        )
    if task:
        task_laui = task["laui"]
    else:
        connection = catalog.find_named("connection", config["git"]["connection"], project_laui)
        operator = catalog.find_named("operator", MONITOR_OPERATOR, project_laui)
        task_laui = catalog.save(
            {
                "item_type": "task",
                "name": names.monitor_task,
                "description": f"Creates the {stage} validations from Git.",
                "partition": stage,
                "parent_laui": monitor,
                "operator_laui": operator["laui"],
                "connection_laui": connection["laui"],
                "frequency": MONITOR_FREQUENCY,
                "start_date": previous_run(MONITOR_FREQUENCY).isoformat(),
                # A failed check is repeated, so an outage of the Git server ends by itself.
                "total_retries": 100000,
                "retry_interval": 5,
                "payload": json.dumps({"project_laui": project["laui"], "stage": stage}),
                **common,
            }
        )
    catalog.run_task(task_laui)
    return {
        "stage": stage,
        "monitor_task_laui": task_laui,
        "config_laui": config_laui,
        "validations_folder_laui": validations,
        "schedule": config.get("schedule"),
        "warnings": warnings,
    }


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        elif value not in (None, ""):
            merged[key] = value
    return merged


def _check(catalog: CatalogClient, config: dict[str, Any], project_laui: str) -> list[str]:
    git = config.get("git") or {}
    missing = [key for key in ("repo_url", "branch", "connection") if not git.get(key)]
    if missing:
        raise StartError(f"Set {', '.join(missing)} to start this stage")
    try:
        check_repo_url(git["repo_url"])
    except GitError as e:
        raise StartError(str(e)) from e
    git.setdefault("folder_path", "validations")

    connections = git.get("connections") or {}
    for name in {git["connection"], *connections.values()}:
        try:
            catalog.find_named("connection", name, project_laui)
        except CatalogError as e:
            raise StartError(str(e)) from e

    run_status = config.get("run_status") or {}
    if not run_status.get("action"):
        return []
    try:
        request = find_run_status(catalog, run_status, project_laui)
        find_run_details(catalog, run_status, project_laui)
    except CatalogError as e:
        raise StartError(str(e)) from e
    if config.get("schedule"):
        return []
    try:
        schedule = catalog.run_sync_action(request).get("schedule")
        if schedule:
            config["schedule"] = to_utc_cron(schedule["cron"], schedule["time_zone"])
            return []
        reason = "it reports no schedule"
    except (CatalogError, ScheduleError) as e:
        reason = str(e)
    return [
        f"The schedule could not be read from {run_status['action']}: {reason}. "
        "Validations need a frequency in their header until this is fixed."
    ]
