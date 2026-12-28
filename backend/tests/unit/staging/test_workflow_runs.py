# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import pytest

from src.core.staging import workflow_runs as module
from src.core.staging.catalog import CatalogError
from src.core.staging.workflow_runs import workflow_run_jobs, workflow_runs
from src.core.task.action.output_formats import check_output
from tests.unit.staging.fakes import FakeCatalog

FIRST, SECOND = "2026-05-01T04:00:00+00:00", "2026-05-02T04:00:00+00:00"
SHA = "a" * 40


def past(date, state="success", minute=0, commit=SHA, error=None):
    start = date.replace("T04:00", f"T04:{minute:02}")
    return {
        "state": state,
        "logical_date": date,
        "start": start,
        "duration": 60,
        "commit": commit,
        "error": error,
    }


@pytest.fixture
def pipeline(monkeypatch):
    catalog, runs = FakeCatalog(), {}
    catalog.add("folder.workflow", "shop", "p", laui="w")
    monkeypatch.setattr(module, "histories", lambda *_: runs)

    def add(name, state, logical_date, *history):
        laui = catalog.add(
            "task",
            name,
            "w",
            laui=name,
            state=state,
            frequency="0 4 * * *",
            logical_date=logical_date,
        )
        runs[laui] = list(history)

    catalog.add_job = add
    return catalog


def test_a_run_is_what_all_tasks_did_for_one_date(pipeline, tmp_path):
    pipeline.add_job("seed", "success", SECOND, past(SECOND), past(FIRST))
    pipeline.add_job(
        "orders", "error", SECOND, past(SECOND, "error", 5, error="Bad SQL"), past(FIRST, minute=2)
    )
    pipeline.add_job("revenue", "scheduled", SECOND, past(FIRST, minute=4))
    status = check_output("run_status", workflow_runs(pipeline, "w", logs_dir=tmp_path), "A")
    second, first = status["runs"]
    assert (second["state"], second["commit"], second["scheduled"]) == ("failed", SHA, True)
    assert (first["state"], first["start"], first["end"]) == (
        "succeeded",
        "2026-05-01T04:00:00Z",
        "2026-05-01T04:05:00Z",
    )
    assert status["schedule"]["cron"] == "0 4 * * *"
    assert first["url"] == "/path?itemtype=folder.workflow&itemname=shop&laui=w"

    page = check_output(
        "run_details", workflow_run_jobs(pipeline, "w", second["id"], logs_dir=tmp_path), "A"
    )
    assert page["final"] is False
    assert {job["name"]: (job["state"], job["error"]) for job in page["items"]} == {
        "seed": ("succeeded", None),
        "orders": ("failed", "Bad SQL"),
        "revenue": ("pending", None),
    }


def test_a_run_goes_on_until_every_task_is_done(pipeline, tmp_path):
    pipeline.add_job("seed", "success", SECOND, past(FIRST))
    pipeline.add_job("orders", "scheduled", FIRST)
    # Its first date is later: it was added after this run.
    pipeline.add_job("new", "scheduled", SECOND)
    (run,) = workflow_runs(pipeline, "w", logs_dir=tmp_path)["runs"]
    assert (run["state"], run["end"]) == ("running", None)
    jobs = workflow_run_jobs(pipeline, "w", FIRST, logs_dir=tmp_path)["items"]
    assert [job["name"] for job in jobs] == ["seed", "orders"]


def test_problems_are_explained(pipeline, tmp_path):
    with pytest.raises(CatalogError, match="workflow_laui"):
        workflow_runs(pipeline, "", logs_dir=tmp_path)
    with pytest.raises(CatalogError, match="no tasks"):
        workflow_runs(pipeline, "w", logs_dir=tmp_path)
    pipeline.add_job("seed", "scheduled", SECOND)
    with pytest.raises(CatalogError, match="no run for"):
        workflow_run_jobs(pipeline, "w", FIRST, logs_dir=tmp_path)
