# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import json

import pytest

from src.core.staging.catalog import CatalogError
from src.core.staging.start import StartError, start_stage
from tests.unit.staging.fakes import PROJECT, FakeCatalog

SETTINGS = {
    "git": {
        "repo_url": "https://example.com/shop.git",
        "branch": "beta",
        "connection": "github",
        "connections": {"warehouse": "warehouse_beta"},
    },
    "run_status": {"action": "PipelineRunStatus", "connection": "pipeline_beta"},
    "parameters": {"dataset": "shop_beta"},
}


@pytest.fixture
def catalog():
    fake = FakeCatalog()
    fake.add("operator.leastaction", "LeastActionGitMonitor", "operators", laui="operator")
    fake.add("connection.git", "github", "connections", laui="github", content={})
    fake.add("connection.x", "warehouse_beta", "connections", content={})
    fake.add("connection.x", "pipeline_beta", "connections", laui="pipeline")
    fake.add("action", "PipelineRunStatus", "actions", laui="status", output_format="run_status")
    fake.add("action", "PipelineRunDetails", "actions", output_format="run_details")
    fake.sync_result = {"runs": [], "schedule": {"cron": "0 6 * * *", "time_zone": "Europe/Berlin"}}
    return fake


def test_creates_everything_and_runs_the_monitor(catalog):
    result = start_stage(catalog, PROJECT, "beta", SETTINGS)
    names = {item["name"] for item in catalog.items.values()}
    assert {"beta_monitor", "beta_validations", "asset", "beta_reports", "beta_stage"} <= names
    task = catalog.items[result["monitor_task_laui"]]
    assert (task["name"], task["partition"]) == ("beta_git_monitor", "beta")
    assert json.loads(task["payload"]) == {"project_laui": PROJECT, "stage": "beta"}
    assert catalog.ran == [result["monitor_task_laui"]]
    config = catalog.items[result["config_laui"]]["content"]
    assert config["schedule"] == "0 4 * * *"
    assert config["git"]["folder_path"] == "validations"
    assert config["parameters"]["staging"] == "beta"
    reports = catalog.items[config["parameters"]["report_folder"]]
    assert reports["name"] == "beta_reports"
    assert result["warnings"] == []


def test_starting_again_changes_nothing_else(catalog):
    first = start_stage(catalog, PROJECT, "beta", SETTINGS)
    count = len(catalog.items)
    config = catalog.items[first["config_laui"]]["content"]
    config["schedule"] = "0 5 * * *"
    second = start_stage(catalog, PROJECT, "beta")
    assert len(catalog.items) == count
    assert second["monitor_task_laui"] == first["monitor_task_laui"]
    assert second["schedule"] == "0 5 * * *"


def test_schedule_is_read_with_the_named_action(catalog):
    start_stage(catalog, PROJECT, "beta", SETTINGS)
    assert catalog.sync_calls == [
        {"item_laui": "status", "connection_laui": "pipeline", "action_variables": {}}
    ]


@pytest.mark.parametrize("result", [CatalogError("Access denied"), {"runs": [], "schedule": None}])
def test_unreadable_schedule_is_a_warning(catalog, result):
    catalog.sync_result = result
    assert "could not be read" in start_stage(catalog, PROJECT, "beta", SETTINGS)["warnings"][0]
    assert catalog.ran


def test_a_project_without_a_pipeline_can_start(catalog):
    settings = {key: value for key, value in SETTINGS.items() if key != "run_status"}
    assert start_stage(catalog, PROJECT, "beta", settings)["warnings"] == []
    assert catalog.sync_calls == []


def test_the_action_must_return_run_status(catalog):
    catalog.add("action", "Other", "actions")
    with pytest.raises(StartError, match="run_status format"):
        start_stage(catalog, PROJECT, "beta", {**SETTINGS, "run_status": {"action": "Other"}})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"repo_url": None}, "repo_url"),
        ({"repo_url": "file:///srv/repo"}, "must start with"),
        ({"connection": "missing"}, "missing"),
    ],
)
def test_bad_settings_create_nothing(catalog, changes, message):
    count = len(catalog.items)
    settings = {**SETTINGS, "git": {**SETTINGS["git"], **changes}}
    with pytest.raises(StartError, match=message):
        start_stage(catalog, PROJECT, "beta", settings)
    assert len(catalog.items) == count


def test_the_jobs_of_a_run_need_an_action_too(catalog):
    catalog.add("action", "Mine", "actions", output_format="run_status")
    catalog.add("action", "MyJobs", "actions", output_format="run_details")
    with pytest.raises(StartError, match="details_action"):
        start_stage(catalog, PROJECT, "beta", {**SETTINGS, "run_status": {"action": "Mine"}})
    named = {"action": "Mine", "details_action": "MyJobs"}
    assert start_stage(catalog, PROJECT, "beta", {**SETTINGS, "run_status": named})
