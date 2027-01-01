# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import asyncio
import json

import pytest
from fastmcp import FastMCP

from src.core.mcp import staging_tools
from src.core.mcp.agent import execute_tool

NEW, OLD = "a" * 40, "b" * 40
RUN = {"id": "r1", "commit": OLD, "state": "succeeded", "end": "2026-05-02T04:20:00Z"}
RESULT = {
    "run": RUN,
    "included_in": None,
    "status": "failed",
    "jobs": {"total": 1, "counts": {"succeeded": 1}},
    "validations": {"total": 1, "counts": {"failed": 1}},
}
REQUEST = {"item_laui": "details", "connection_laui": "c", "action_variables": {"x": 1}}


def commit(sha):
    return {"sha": sha, "subject": "s", "author": "a", "date": "d", "branches": ["beta"]}


class Api:
    """Answers the two endpoints the tools use."""

    def __init__(self):
        self.ran = []
        self.items = {}
        self.stage = {"started": True, "runs": [RUN], "run_error": None, "details_request": REQUEST}
        for name in ("Status", "ValidationStatus", "ValidationDetails"):
            self.items[f"LeastActionGit{name}"] = [{"laui": name, "project_laui": "other"}]

    async def __call__(self, method, path, json=None, **_):
        if path == "catalog/search":
            name = json["item_filter"]["name"]
            return {"items": [{"name": name, **item} for item in self.items.get(name, [])]}
        assert path == "action/sync"
        self.ran.append(json)
        return {
            "Status": {"result": {"beta": [commit(NEW), commit(OLD)], "prod_only": []}},
            "ValidationStatus": {
                "result": {
                    "scheduler_running": True,
                    "complete": True,
                    "stages": {"beta": self.stage, "prod": {"started": False}},
                    "commits": {NEW: {"beta": {**RESULT, "run": None}}, OLD: {"beta": RESULT}},
                }
            },
            "ValidationDetails": {"result": {"items": [], "failed": [1]}},
            "details": {"result": {"items": [{"name": "orders"}], "complete": True}},
            "broken": {"error": "Git does not answer"},
        }[json["item_laui"]]


@pytest.fixture
def api(monkeypatch):
    api = Api()
    monkeypatch.setattr(staging_tools, "mcp_api", api)
    return api


def call(name, access=lambda _: None, **arguments):
    mcp = FastMCP("test")
    staging_tools.register_staging_tools(mcp, [], access)
    return json.loads(asyncio.run(execute_tool(mcp, f"get_git_staging_{name}", arguments)))


def test_status_joins_commits_with_their_results(api):
    found = call("status", project_laui="p")
    assert [c["sha"] for c in found["commits"]] == [NEW, OLD]
    assert found["commits"][1]["beta"]["validations"] == {"failed": 1}
    assert found["commits"][1]["prod"] is None
    assert found["stages"]["prod"] == {"started": False}


@pytest.mark.parametrize("asked, sha", [("", OLD), ("aaaaaaa", NEW), ("c" * 40, "c" * 40)])
def test_validations_choose_the_commit(api, asked, sha):
    found = call("validations", project_laui="p", commit=asked)
    assert found["commit"] == sha
    assert api.ran[-1]["action_variables"]["commit"] == sha
    assert "failed" not in found


def test_an_unknown_commit_is_not_replaced(api):
    assert "not among" in (call("validations", project_laui="p", commit="123"))["error"]


def test_jobs_use_the_action_of_the_stage(api):
    found = call("jobs", project_laui="p", states=["failed"])
    assert found["items"] == [{"name": "orders"}]
    assert api.ran[-1]["item_laui"] == "details"
    assert api.ran[-1]["action_variables"] == {"x": 1, "run_id": "r1"}
    assert api.ran[-1]["view"]["states"] == ["failed"]
    assert "r1" in (call("jobs", project_laui="p", run_id="gone"))["error"]
    api.stage = {"started": False}
    assert "name no action" in (call("jobs", project_laui="p"))["error"]


def test_errors_and_the_projects_own_action(api):
    api.items["LeastActionGitStatus"].append({"laui": "broken", "project_laui": "p"})
    assert (call("status", project_laui="p"))["error"] == "Git does not answer"
    assert "commits" in call("status", project_laui="q")
    api.items.clear()
    assert "not installed" in (call("status", project_laui="p"))["error"]


@pytest.mark.parametrize("name", ["status", "validations", "jobs"])
def test_access_is_checked_first(api, name):
    denied = call(name, access=lambda tool: {"error": tool}, project_laui="p")
    assert denied == {"error": f"get_git_staging_{name}"}
    assert not api.ran
