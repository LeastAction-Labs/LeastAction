# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import pytest

from src.common.exceptions import UnprocessableEntityError
from src.core.task.action.output_formats import check_output

RUN = {"id": "1", "state": "succeeded", "start": "2026-05-02T04:00:00Z"}


def test_a_service_that_knows_no_commits_is_accepted():
    status = check_output(
        "run_status",
        {
            "runs": [RUN, {**RUN, "id": "2", "start": "2026-05-03T04:00:00+02:00"}],
        },
        "AirflowRunStatus",
    )
    assert [run["id"] for run in status["runs"]] == ["2", "1"]
    assert status["runs"][0]["commit"] is None
    assert status["schedule"] is None


@pytest.mark.parametrize(
    ("result", "problem"),
    [
        (None, "result"),
        (True, "result"),
        ({}, "runs: Field required"),
        ({"runs": [{**RUN, "state": "SUCCESS"}]}, "runs.0.state"),
        ({"runs": [{**RUN, "start": "2026-05-02T04:00:00"}]}, "runs.0.start"),
        ({"runs": [{**RUN, "commit": "main"}]}, "runs.0.commit"),
        ({"runs": [{**RUN, "url": "javascript:alert(1)"}]}, "runs.0.url"),
        ({"runs": [{**RUN, "url": "//example.com"}]}, "runs.0.url"),
        ({"runs": [{**RUN, "steps": []}]}, "runs.0.steps"),
        ({"runs": [], "schedule": {"cron": "daily"}}, "schedule"),
    ],
)
def test_other_results_are_refused_with_the_reason(result, problem):
    with pytest.raises(UnprocessableEntityError) as error:
        check_output("run_status", result, "MyRunStatus")
    assert "MyRunStatus" in error.value.message
    assert problem in error.value.detail


def test_run_details():
    job = {"name": "orders", "state": "failed", "url": "/path?laui=1"}
    page = check_output("run_details", {"state": "succeeded", "items": [job]}, "A")
    assert page["final"] is True
    assert page["next_page_token"] is None
    assert page["items"][0]["error"] is None
    assert check_output("run_details", {"state": "running", "items": []}, "A")["final"] is False
    kept_open = {"state": "succeeded", "final": False, "items": []}
    assert check_output("run_details", kept_open, "A")["final"] is False
    with pytest.raises(UnprocessableEntityError) as error:
        check_output("run_details", {"items": [{**job, "state": "OK"}]}, "A")
    assert "state: Field required" in error.value.detail
