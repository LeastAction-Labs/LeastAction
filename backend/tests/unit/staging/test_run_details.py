# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import json
from datetime import UTC, datetime, timedelta

from src.core.staging.run_details import read_output, read_project, scheduler_running, task_runs
from tests.unit.staging.fakes import PROJECT, FakeCatalog


def write_run(logs, task, day, session, records):
    folder = logs / "category=TASK_HISTORY" / f"task_laui={task}" / "yyyy=2026/mm=05" / f"dd={day}"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"level": "INFO", "message": json.dumps(r)}) for r in records]
    (folder / f"202605{day}_040000_000__{session}__check.log").write_text("\n".join(lines))
    (folder / "latest_pre_actions_check_x.log").write_text("not a run")


def record(session, start, state, output=None, **more):
    return {
        "session_id": session,
        "start_time": start,
        "state": state,
        "output": output or {},
        **more,
    }


def test_runs_come_from_the_last_line_newest_first(tmp_path):
    output = {"run_output": {"status": "success", "result": {"message": "Fine"}}}
    write_run(
        tmp_path,
        "t",
        "01",
        "s1",
        [
            record("s1", "2026-05-01T04:00", "scheduled"),
            record("s1", "2026-05-01T04:00", "success", output),
        ],
    )
    write_run(tmp_path, "t", "02", "s2", [record("s2", "2026-05-02T04:00", "scheduled")])
    task = {"state": "running", "last_run_session_id": "s2"}
    newest, oldest = task_runs(tmp_path, "t", task, 10)
    assert (newest["session_id"], newest["state"]) == ("s2", "running")
    assert (oldest["state"], oldest["message"]) == ("success", "Fine")
    # A run without a last line that is not the current one was cut off.
    assert task_runs(tmp_path, "t", {"state": "success"}, 10)[0]["state"] == "unknown"
    assert len(task_runs(tmp_path, "t", task, 1)) == 1


def test_output_format():
    parsed = read_output(
        {
            "run_output": {
                "status": "failed",
                "error": "Row count is outside the limit",
                "result": {
                    "message": "1 of 2 checks failed",
                    "report_laui": "r1",
                    "checks": [
                        {"name": "Row count", "status": "failed", "value": -7.3, "expected": "2%"},
                        {"name": "Odd", "status": "great"},
                        "nonsense",
                    ],
                    "links": [
                        {"label": "Dashboard", "url": "https://example.com"},
                        {"label": "Bad", "url": "javascript:alert(1)"},
                    ],
                },
            }
        }
    )
    assert parsed["error"] == "Row count is outside the limit"
    assert [c["status"] for c in parsed["checks"]] == ["failed", "skipped"]
    assert parsed["checks"][0]["value"] == "-7.3"
    assert parsed["links"] == [{"label": "Dashboard", "url": "https://example.com"}]
    assert parsed["raw"] is None


def test_any_other_output_is_shown_as_text():
    assert read_output({"run_output": {"rows": 5}})["raw"] == '{"run_output": {"rows": 5}}'
    assert read_output({"error": "Boom"})["error"] == "Boom"
    assert read_output({})["raw"] is None
    assert len(read_output({"run_output": {"x": "y" * 9000}})["raw"]) == 2001


def test_reads_a_started_stage(tmp_path):
    catalog = FakeCatalog()
    catalog.add("folder.workflow", "beta_monitor", PROJECT, laui="m")
    catalog.add("folder.workflow", "beta_validations", PROJECT, laui="v")
    catalog.add(
        "config",
        "beta_stage",
        "v",
        content={"git": {"branch": "beta"}, "run_status": {"action": "PipelineStatus"}},
    )
    catalog.add("action", "PipelineStatus", "x", laui="status", output_format="run_status")
    catalog.add(
        "config",
        "beta_monitor_state",
        "m",
        content={
            "head": "sha",
            "files": {
                "validations/a.sql": {"task": "a", "commit": "sha"},
                "validations/b.sql": {"error": "No header"},
            },
            "removed": [{"task": "old"}],
        },
    )
    catalog.add("task", "beta_git_monitor", "m", state="success")
    pre_actions = [{"name": "LeastActionCheckRunStep", "action_variables": {"step": "x.orders"}}]
    catalog.add("task", "a", "v", actions={"pre_actions": pre_actions})
    catalog.add("task", "old", "v")

    data = read_project(catalog, PROJECT, logs_dir=tmp_path)
    beta = data["stages"]["beta"]
    assert beta["started"]
    assert beta["settings"]["run_status"]["request"]["item_laui"] == "status"
    (error,) = beta["monitor"]["file_errors"]
    assert (error["path"], error["error"]) == ("validations/b.sql", "No header")
    first, old = beta["validations"]
    assert (first["step"], first["commit"], first["removed"]) == ("x.orders", "sha", False)
    assert old["removed"]
    assert data["stages"]["prod"]["started"] is False


def test_scheduler_running():
    now = datetime(2026, 5, 2, tzinfo=UTC)

    def project(status, age):
        heartbeat = (now - timedelta(seconds=age)).isoformat()
        return {"folder_metadata": {"cron_status": status, "latest_heartbeat": heartbeat}}

    assert scheduler_running(project("RUNNING", 5), now)
    assert not scheduler_running(project("RUNNING", 600), now)
    assert not scheduler_running(project("STOPPED", 5), now)
    assert not scheduler_running({}, now)
