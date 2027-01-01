# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The Dataform action turns sample API answers into the run_status format."""

import runpy
from pathlib import Path

import pytest

from src.core.task.action.output_formats import check_output

FOLDER = Path(__file__).parents[3] / "onboarding_setup/actions/Google"
REPOSITORY = "projects/shop-beta/locations/us-central1/repositories/shop"
A, C = "a" * 40, "c" * 40
CONFIG = {
    "name": f"{REPOSITORY}/workflowConfigs/daily",
    "releaseConfig": f"{REPOSITORY}/releaseConfigs/beta",
    "cronSchedule": "0 6 * * *",
    "timeZone": "Europe/Berlin",
}
ANSWERS = {
    f"{REPOSITORY}/workflowConfigs": {"workflowConfigs": [CONFIG]},
    f"{REPOSITORY}/workflowConfigs/daily": CONFIG,
    f"{REPOSITORY}/releaseConfigs/beta": {
        "releaseCompilationResult": f"{REPOSITORY}/compilationResults/new"
    },
    f"{REPOSITORY}/compilationResults/new": {"resolvedGitCommitSha": C},
    f"{REPOSITORY}/compilationResults/old": {"resolvedGitCommitSha": A},
    f"{REPOSITORY}/workflowInvocations": {
        "workflowInvocations": [
            {
                "name": f"{REPOSITORY}/workflowInvocations/1",
                "workflowConfig": CONFIG["name"],
                "resolvedCompilationResult": f"{REPOSITORY}/compilationResults/old",
                "state": "FAILED",
                "invocationTiming": {
                    "startTime": "2026-05-02T04:00:00.123456789Z",
                    "endTime": "2026-05-02T05:00:00Z",
                },
            },
            {
                "name": f"{REPOSITORY}/workflowInvocations/2",
                "resolvedCompilationResult": f"{REPOSITORY}/compilationResults/new",
                "state": "CANCELING",
                "invocationTiming": {"startTime": "2026-05-02T09:00:00Z"},
            },
        ]
    },
    f"{REPOSITORY}/workflowInvocations/1:query": {
        "workflowInvocationActions": [
            {
                "target": {"database": "shop-beta", "schema": "analytics", "name": "orders"},
                "state": "SUCCEEDED",
                "invocationTiming": {
                    "startTime": "2026-05-02T04:01:00Z",
                    "endTime": "2026-05-02T04:02:00Z",
                },
            },
            {
                "target": {"schema": "analytics", "name": "items"},
                "state": "FAILED",
                "failureReason": "Bad SQL",
            },
            {"target": {"schema": "analytics", "name": "old"}, "state": "DISABLED"},
        ],
        "nextPageToken": "p2",
    },
    f"{REPOSITORY}/workflowInvocations/1": {"state": "FAILED"},
}


class Response:
    text = ""

    def __init__(self, body, status_code):
        self.body, self.status_code = body, status_code

    def json(self):
        return self.body


def run(
    answers=ANSWERS, connection=None, status_code=200, action="GCPDataformRunStatus", **variables
):
    code = {}
    exec(runpy.run_path(str(FOLDER / f"{action}.py"))["codeblock"]["main.py"], code)

    class Session:
        def get(self, url, params=None, timeout=None):
            path = url.split("/v1/", 1)[1]
            found = path in answers
            return Response(answers.get(path), status_code if found else 404)

    code["requests"].Session, real = Session, code["requests"].Session
    try:
        settings = {
            "project_id": "shop-beta",
            "location": "us-central1",
            "repository": "shop",
            "api_endpoint": "http://test",
        }
        return code["run"]({"connection": {**settings, **(connection or {})}}, **variables)
    finally:
        code["requests"].Session = real


@pytest.mark.parametrize("workflow_config", ["", "daily"])
def test_result_matches_the_format(workflow_config):
    status = check_output(
        "run_status", run(workflow_config=workflow_config), "GCPDataformRunStatus"
    )
    assert status["released_commit"] == C
    assert status["schedule"]["time_zone"] == "Europe/Berlin"
    assert status["schedule"]["next_run"]
    by_hand, scheduled = status["runs"]
    assert (by_hand["commit"], by_hand["state"], by_hand["scheduled"]) == (C, "running", False)
    assert (scheduled["commit"], scheduled["state"], scheduled["scheduled"]) == (A, "failed", True)
    assert scheduled["url"].endswith("/workflows/1?project=shop-beta")


def test_jobs_of_a_run_are_returned_page_by_page():
    page = check_output(
        "run_details", run(action="GCPDataformRunDetails", run_id="1"), "GCPDataformRunDetails"
    )
    assert (page["state"], page["final"], page["next_page_token"]) == ("failed", True, "p2")
    assert [(job["name"], job["state"], job["error"]) for job in page["items"]] == [
        ("analytics.orders", "succeeded", None),
        ("analytics.items", "failed", "Bad SQL"),
        ("analytics.old", "skipped", None),
    ]


def test_problems_are_explained():
    with pytest.raises(ValueError, match="needs repository"):
        run(connection={"repository": ""})
    with pytest.raises(ValueError, match="may not read"):
        run(status_code=403)
    with pytest.raises(ValueError, match="service_account_json"):
        run(connection={"api_endpoint": ""})
    several = {f"{REPOSITORY}/workflowConfigs": {"workflowConfigs": [CONFIG, CONFIG]}}
    with pytest.raises(ValueError, match="2 scheduled workflow configurations"):
        run(answers=several)
