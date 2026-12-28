# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from datetime import UTC, datetime

import pytest

from src.core.staging import step_check
from src.core.staging.catalog import CatalogError
from src.core.staging.step_check import cached, check_step, step_status
from tests.unit.staging.fakes import PROJECT, FakeCatalog

SINCE = datetime(2026, 5, 2, 4, tzinfo=UTC)


@pytest.fixture(autouse=True)
def cache_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(step_check.tempfile, "gettempdir", lambda: str(tmp_path))


def run(day, state, scheduled=True):
    return {
        "scheduled": scheduled,
        "start": f"2026-05-0{day}T04:00:01Z",
        "steps": [{"name": "orders", "state": state}],
    }


@pytest.mark.parametrize(
    ("runs", "done", "message"),
    [
        ([run(1, "succeeded")], False, "not started"),
        ([run(2, "succeeded")], True, "is done"),
        ([run(2, "running")], False, "is running"),
        ([run(2, "failed")], False, "waiting for a run that completes it"),
        # A later scheduled run that completes the step unblocks the validation.
        ([run(3, "succeeded"), run(2, "failed")], True, "is done"),
        # A run started by hand does not count.
        ([run(2, "succeeded", scheduled=False)], False, "not started"),
    ],
)
def test_step_status(runs, done, message):
    result = step_status({"runs": runs}, "orders", SINCE)
    assert result[0] is done
    assert message in result[1]


def test_unknown_step():
    assert step_status({"runs": [run(2, "succeeded")]}, "items", SINCE)[1].endswith(
        "not in the run"
    )


def test_uses_the_action_named_in_the_stage_settings():
    catalog = FakeCatalog()
    catalog.add("folder.workflow", "beta_validations", PROJECT, laui="v")
    catalog.add("config", "beta_stage", "v", content={"run_status": {"action": "PipelineStatus"}})
    catalog.add("action", "PipelineStatus", "a", laui="status", output_format="run_status")
    catalog.sync_result = {"runs": [run(2, "succeeded")]}
    task = {"logical_date": "2026-05-02T04:00:00Z", "project_laui": PROJECT, "partition": "beta"}
    for _ in range(3):
        assert check_step(catalog, {"task": task, "user_laui": "u"}, "orders")[0]
    assert [call["item_laui"] for call in catalog.sync_calls] == ["status"]


def test_answers_and_errors_are_shared_for_a_while():
    calls = []

    def fail():
        calls.append(1)
        raise CatalogError("Down")

    for _ in range(2):
        with pytest.raises(CatalogError, match="Down"):
            cached("a", fail)
    assert len(calls) == 1
    assert cached("b", lambda: {"runs": []}) == {"runs": []}
    assert cached("a", lambda: {"runs": [1]}, seconds=-1) == {"runs": [1]}
