# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from datetime import UTC, datetime

import pytest

from src.core.staging import cache
from src.core.staging.cache import cached
from src.core.staging.catalog import CatalogError
from src.core.staging.step_check import check_step, scheduled_run, step_status
from tests.unit.staging.fakes import PROJECT, FakeCatalog

SINCE = datetime(2026, 5, 2, 4, tzinfo=UTC)


@pytest.fixture(autouse=True)
def cache_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(cache.tempfile, "gettempdir", lambda: str(tmp_path))


def run(day, scheduled=True):
    return {
        "id": str(day),
        "scheduled": scheduled,
        "start": f"2026-05-0{day}T04:00:01Z",
        "end": None,
    }


@pytest.mark.parametrize(
    ("runs", "found"),
    [
        ([run(1)], None),
        ([run(2), run(1)], "2"),
        # A later scheduled run that completes the step unblocks the validation.
        ([run(3), run(2)], "3"),
        # A run started by hand does not count.
        ([run(2, scheduled=False)], None),
    ],
)
def test_scheduled_run(runs, found):
    assert (scheduled_run(runs, SINCE) or {}).get("id") == found


@pytest.mark.parametrize(
    ("state", "done", "message"),
    [
        ("succeeded", True, "is done"),
        ("running", False, "is running"),
        ("failed", False, "waiting for a run that completes it"),
    ],
)
def test_step_status(state, done, message):
    result = step_status({"orders": [state, None, None]}, "orders")
    assert result[0] is done
    assert message in result[1]
    assert step_status({}, "items")[1].endswith("not in the run")


def test_uses_the_actions_of_the_stage_settings():
    catalog = FakeCatalog()
    catalog.add("folder.workflow", "beta_validations", PROJECT, laui="v")
    settings = {"action": "ShopRunStatus", "variables": {"workflow": "daily"}}
    catalog.add("config", "beta_stage", "v", content={"run_status": settings})
    catalog.add("action", "ShopRunStatus", "a", laui="status", output_format="run_status")
    catalog.add("action", "ShopRunDetails", "a", laui="details", output_format="run_details")
    index = {"orders": ["succeeded", None, None], "items": ["failed", None, None]}
    catalog.sync_result = lambda request: (
        {"runs": [run(2)]}
        if request["item_laui"] == "status"
        else {"complete": True, "error": None, "index": index}
    )
    task = {"logical_date": "2026-05-02T04:00:00Z", "project_laui": PROJECT, "partition": "beta"}
    for _ in range(3):
        assert check_step(catalog, {"task": task, "user_laui": "u"}, "orders")[0]
    assert not check_step(catalog, {"task": task, "user_laui": "u"}, "items")[0]
    # Every task on the worker shares these two answers.
    assert [call["item_laui"] for call in catalog.sync_calls] == ["status", "details"]
    assert catalog.sync_calls[1]["action_variables"] == {"workflow": "daily", "run_id": "2"}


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
