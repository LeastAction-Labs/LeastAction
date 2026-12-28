# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Names and settings of the two stages, beta and prod."""

from dataclasses import dataclass
from typing import Any

from src.core.staging.catalog import CatalogClient, CatalogError

STAGES = ("beta", "prod")
MONITOR_FREQUENCY = "*/5 * * * *"


@dataclass(frozen=True)
class StageNames:
    stage: str

    def __post_init__(self):
        if self.stage not in STAGES:
            raise ValueError(f"Stage must be one of {', '.join(STAGES)}, not '{self.stage}'")

    @property
    def monitor_folder(self) -> str:
        return f"{self.stage}_monitor"

    @property
    def validations_folder(self) -> str:
        return f"{self.stage}_validations"

    @property
    def reports_folder(self) -> str:
        return f"{self.stage}_reports"

    @property
    def stage_config(self) -> str:
        return f"{self.stage}_stage"

    @property
    def state_config(self) -> str:
        return f"{self.stage}_monitor_state"

    @property
    def files_config(self) -> str:
        return f"{self.stage}_monitor_files"

    @property
    def monitor_task(self) -> str:
        return f"{self.stage}_git_monitor"


@dataclass
class Stage:
    """What Start created for a stage. `config` is None until Start has run."""

    names: StageNames
    project: dict[str, Any]
    monitor_folder: str | None = None
    validations_folder: str | None = None
    config_laui: str | None = None
    config: dict[str, Any] | None = None

    @property
    def git(self) -> dict[str, Any]:
        return (self.config or {}).get("git") or {}

    @property
    def run_status(self) -> dict[str, Any]:
        """Which sync action reports this stage's runs: {action, connection, variables}."""
        return (self.config or {}).get("run_status") or {}

    def connection_name(self, alias: str) -> str:
        """Resolve an alias such as "warehouse" to this stage's connection name."""
        return (self.git.get("connections") or {}).get(alias, alias)


def load_project(catalog: CatalogClient, project_laui: str) -> dict[str, Any]:
    project = catalog.get(project_laui)
    if project.get("item_type") != "folder.project":
        raise CatalogError(f"Item {project_laui} is not a project")
    project["account_laui"] = str(project.get("account_laui"))
    return project


def load_stage(catalog: CatalogClient, project: dict[str, Any], stage: str) -> Stage:
    names = StageNames(stage)
    found = Stage(names=names, project=project)
    monitor = catalog.child("folder.workflow", project["laui"], names.monitor_folder)
    validations = catalog.child("folder.workflow", project["laui"], names.validations_folder)
    found.monitor_folder = monitor["laui"] if monitor else None
    if validations:
        found.validations_folder = validations["laui"]
        config = catalog.child("config", validations["laui"], names.stage_config)
        if config:
            found.config_laui = config["laui"]
            found.config = catalog.get(config["laui"]).get("content") or {}
    return found


def load_connection(catalog: CatalogClient, stage: Stage, alias: str) -> dict[str, Any]:
    name = stage.connection_name(alias)
    item = catalog.find_named("connection", name, stage.project["laui"])
    return catalog.get(item["laui"]).get("content") or {}


def find_run_status(
    catalog: CatalogClient, settings: dict[str, Any], project_laui: str
) -> dict[str, Any]:
    """The sync API request for a stage's "run_status" setting."""
    return _request(catalog, settings, settings["action"], "run_status", project_laui)


def find_run_details(
    catalog: CatalogClient, settings: dict[str, Any], project_laui: str
) -> dict[str, Any]:
    """The same for the jobs of a run. The page and the wait check add the run_id.

    Without "details_action", the action is found by name: AbcRunStatus has AbcRunDetails.
    """
    name = settings.get("details_action")
    if not name:
        if not settings["action"].endswith("RunStatus"):
            raise CatalogError('The stage\'s run_status setting needs a "details_action"')
        name = settings["action"].removesuffix("RunStatus") + "RunDetails"
    return _request(catalog, settings, name, "run_details", project_laui)


def _request(
    catalog: CatalogClient,
    settings: dict[str, Any],
    name: str,
    output_format: str,
    project_laui: str,
) -> dict[str, Any]:
    action = catalog.find_named("action", name, project_laui, include=["output_format"])
    if action.get("output_format") != output_format:
        raise CatalogError(f"The action '{name}' does not return the {output_format} format")
    connection = settings.get("connection")
    return {
        "item_laui": action["laui"],
        "connection_laui": (
            catalog.find_named("connection", connection, project_laui)["laui"]
            if connection
            else None
        ),
        "action_variables": settings.get("variables") or {},
    }
