# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import json
from datetime import UTC, datetime, timedelta

import pytest

from src.core.staging import monitor
from src.core.staging.git_repo import GitError
from src.core.staging.monitor import MonitorError, load_state, run_monitor
from src.core.staging.stage import load_project, load_stage
from tests.unit.staging.fakes import PROJECT, FakeCatalog

NOW = datetime(2026, 5, 2, 10, 0, tzinfo=UTC)
CONFIG = {
    "parameters": {"staging": "beta"},
    "schedule": "0 4 * * *",
    "git": {
        "repo_url": "https://example.com/shop.git",
        "branch": "beta",
        "folder_path": "validations",
        "connection": "github",
        "connections": {"warehouse": "bq_beta", "alerts": "alerts_beta"},
    },
}


def header(**changes):
    meta = {
        "name": "orders_check",
        "operator_name": "GCPBigQueryValidatorSQL",
        "connection_name": "warehouse",
        "actions": {
            "pre_actions": [
                {
                    "action_name": "LeastActionCheckRunStep",
                    "connection_name": "alerts",
                    "action_variables": {"step": "analytics.orders"},
                }
            ]
        },
        **changes,
    }
    return f"/* {json.dumps(meta)} */\nqueries: []"


class FakeRepo:
    def __init__(self, head, files):
        self.commit, self.contents = head, files

    def __call__(self, url, branches, **_):
        assert (url, branches) == ("https://example.com/shop.git", ["beta"])
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def head(self, branch):
        return self.commit

    def files(self, branch, folder):
        return {path: content for path, content in self.contents.items()}

    def read(self, blob):
        return blob

    def download(self, blobs):
        self.downloaded = blobs


@pytest.fixture
def catalog():
    fake = FakeCatalog()
    fake.add("folder.workflow", "beta_monitor", PROJECT, laui="monitor")
    fake.add("folder.workflow", "beta_validations", PROJECT, laui="validations")
    fake.add("config", "beta_stage", "validations", content=CONFIG)
    for name in ("github", "bq_beta", "alerts_beta"):
        fake.add("connection.x", name, "connections", laui=name, content={})
    fake.add("operator.bigquery", "GCPBigQueryValidatorSQL", "operators", laui="operator")
    fake.add("action", "LeastActionCheckRunStep", "actions", laui="action")
    return fake


def check(catalog, head, files, **kwargs):
    kwargs.setdefault("now", NOW)
    return run_monitor(catalog, PROJECT, "beta", open_repo=FakeRepo(head, files), **kwargs)


def state(catalog):
    return load_state(catalog, load_stage(catalog, load_project(catalog, PROJECT), "beta"))


def tasks(catalog):
    return {item["name"]: item for item in catalog.search("task")}


def task_saves(catalog):
    return [body for body in catalog.saved if body["item_type"] == "task"]


def test_creates_the_task_for_the_stage(catalog):
    result = check(catalog, "sha1", {"validations/orders.sql": header()})
    task = tasks(catalog)["orders_check"]
    assert task["partition"] == "beta"
    assert task["parent_laui"] == "validations"
    assert task["connection_laui"] == "bq_beta"
    assert task["frequency"] == "0 4 * * *"
    # Today's slot, so today's Dataform run can be checked right away.
    assert task["start_date"] == "2026-05-02T04:00:00+00:00"
    assert task["payload"] == "queries: []"
    assert task["actions"]["pre_actions"] == [
        {
            "laui": "action",
            "action_variables": {"step": "analytics.orders"},
            "connection_laui": "alerts_beta",
        }
    ]
    assert result["message"] == "1 of 1 validations synced at sha1"
    assert state(catalog)["syncs"] == [{"commit": "sha1", "at": NOW.isoformat()}]


def test_only_changed_files_are_saved(catalog):
    files = {
        "validations/orders.sql": header(),
        "validations/items.sql": header(name="items_check"),
    }
    check(catalog, "sha1", files)
    catalog.saved.clear()
    check(catalog, "sha1", files)
    assert task_saves(catalog) == []

    files["validations/items.sql"] = header(name="items_check", priority=2)
    check(catalog, "sha2", files)
    (saved,) = task_saves(catalog)
    assert saved["name"] == "items_check"
    # The API refuses a scheduled task without one.
    assert saved["start_date"] == "2026-05-02T04:00:00+00:00"
    entries = state(catalog)["files"]
    assert entries["validations/orders.sql"]["commit"] == "sha1"
    assert entries["validations/items.sql"]["commit"] == "sha2"
    assert [sync["commit"] for sync in state(catalog)["syncs"]] == ["sha1", "sha2"]


def test_changed_settings_save_every_task_again(catalog):
    files = {"validations/orders.sql": header()}
    check(catalog, "sha1", files)
    config = catalog.search("config", name="beta_stage")[0]
    catalog.items[config["laui"]]["content"]["parameters"] = {"staging": "beta", "gcp_project": "p"}
    catalog.saved.clear()
    check(catalog, "sha1", files)
    assert len(task_saves(catalog)) == 1


def test_running_task_is_left_alone_until_it_ends(catalog):
    check(catalog, "sha1", {"validations/orders.sql": header()})
    laui = tasks(catalog)["orders_check"]["laui"]
    catalog.items[laui]["state"] = "running"
    catalog.saved.clear()
    changed = {"validations/orders.sql": header(priority=2)}
    check(catalog, "sha2", changed)
    assert task_saves(catalog) == []
    assert state(catalog)["syncs"][-1]["commit"] == "sha1"

    catalog.items[laui]["state"] = "success"
    check(catalog, "sha2", changed)
    assert len(task_saves(catalog)) == 1
    assert state(catalog)["syncs"][-1]["commit"] == "sha2"


def test_deleted_file_is_reported_and_its_task_kept(catalog):
    files = {"validations/orders.sql": header()}
    check(catalog, "sha1", files)
    check(catalog, "sha2", {})
    assert "orders_check" in tasks(catalog)
    assert [entry["task"] for entry in state(catalog)["removed"]] == ["orders_check"]
    check(catalog, "sha3", files)
    assert state(catalog)["removed"] == []


def test_moved_file_keeps_its_task(catalog):
    check(catalog, "sha1", {"validations/orders.sql": header()})
    check(catalog, "sha2", {"validations/sales/orders.sql": header()})
    assert state(catalog)["removed"] == []
    assert len(tasks(catalog)) == 1


def test_file_for_the_other_stage_is_skipped(catalog):
    result = check(catalog, "sha1", {"validations/orders.sql": header(stages=["prod"])})
    assert tasks(catalog) == {}
    assert result["checks"] == []


def test_one_bad_file_does_not_stop_the_others(catalog):
    files = {
        "validations/a.sql": "select 1",
        "validations/b.sql": header(name="b", connection_name="nope"),
        "validations/c.sql": header(),
        "validations/d.sql": header(),
    }
    result = check(catalog, "sha1", files)
    assert list(tasks(catalog)) == ["orders_check"]
    errors = {p: e["error"] for p, e in state(catalog)["files"].items() if e.get("error")}
    assert "No header" in errors["validations/a.sql"]
    assert "nope" in errors["validations/b.sql"]
    assert "already defines" in errors["validations/d.sql"]
    assert result["message"].startswith("1 of 4")


def test_a_task_from_elsewhere_is_not_taken_over(catalog):
    catalog.add("task", "orders_check", "other_folder", partition="beta")
    check(catalog, "sha1", {"validations/orders.sql": header()})
    assert task_saves(catalog) == []
    entry = state(catalog)["files"]["validations/orders.sql"]
    assert "another folder" in entry["error"]


def test_git_failure_is_kept_for_the_page_and_keeps_the_state(catalog):
    check(catalog, "sha1", {"validations/orders.sql": header()})

    def broken(*_, **__):
        raise GitError("Could not reach the Git server.")

    with pytest.raises(MonitorError, match="Could not reach"):
        run_monitor(catalog, PROJECT, "beta", open_repo=broken, now=NOW)
    assert state(catalog)["last_error"] == "Could not reach the Git server."
    assert state(catalog)["head"] == "sha1"


def test_missed_slots_do_not_ask_git_again(catalog):
    files = {"validations/orders.sql": header()}
    check(catalog, "sha1", files)
    late = {"next_run_date": (NOW - timedelta(hours=5)).isoformat()}
    result = check(catalog, "sha2", files, task=late, now=NOW + timedelta(seconds=20))
    assert "less than a minute" in result["message"]
    on_time = {"next_run_date": NOW.isoformat()}
    check(catalog, "sha2", files, task=on_time, now=NOW + timedelta(seconds=20))
    assert state(catalog)["head"] == "sha2"


def test_stage_must_be_started():
    with pytest.raises(MonitorError, match="Start the beta stage"):
        run_monitor(FakeCatalog(), PROJECT, "beta")


def test_progress_of_a_large_sync_is_saved(catalog, monkeypatch):
    monkeypatch.setattr(monitor, "BATCH", 2)
    files = {f"validations/v{i}.sql": header(name=f"v{i}") for i in range(5)}
    check(catalog, "sha1", files)
    parts = [
        len(body["content"]["files"])
        for body in catalog.saved
        if body["name"] == "beta_monitor_files"
    ]
    assert parts == [2, 4, 5]
    assert len(tasks(catalog)) == 5
    # Saved on every check, so it must stay small.
    (small,) = [body for body in catalog.saved if body["name"] == "beta_monitor_state"]
    assert "files" not in small["content"]


def test_a_check_without_changes_saves_no_files(catalog):
    files = {"validations/orders.sql": header()}
    check(catalog, "sha1", files)
    catalog.saved.clear()
    check(catalog, "sha2", files, now=NOW + timedelta(minutes=5))
    assert [body["name"] for body in catalog.saved] == ["beta_monitor_state"]


def test_the_output_lists_problems_first(catalog):
    result = check(catalog, "sha1", {"a.sql": header(name="a"), "b.sql": "no header"})
    assert [item["status"] for item in result["checks"]] == ["failed", "passed"]
