# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import json

import pytest

from src.core.staging import task_history
from src.core.staging.task_history import histories, read_output, task_runs


@pytest.fixture(autouse=True)
def cache_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(task_history.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()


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
    assert task_runs(tmp_path, "t", {"state": "scheduled"}, 10)[0]["state"] == "unknown"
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


def test_a_commit_is_read_from_any_operator():
    sha = "a" * 40
    assert read_output({"run_output": {"commit": sha}})["commit"] == sha
    assert read_output({"run_output": {"result": {"commit": sha}}})["commit"] == sha
    assert read_output({"run_output": {"commit": "main"}})["commit"] is None


def test_history_is_only_read_again_after_a_task_ran_again(tmp_path, monkeypatch):
    done = {"run_output": {"result": {"message": "Fine", "checks": [{"name": "a"}]}}}
    write_run(tmp_path, "t", "01", "s1", [record("s1", "2026-05-01T04:00", "success", done)])
    task = {"laui": "t", "state": "success", "last_run_session_id": "s1", "last_run_date": "1"}
    never = {"laui": "n", "state": "scheduled"}
    read = []
    real = task_history.task_runs
    monkeypatch.setattr(
        task_history, "task_runs", lambda *args: read.append(args[1]) or real(*args)
    )

    first = histories(tmp_path, "folder", [task, never], 10)
    assert first["t"][0]["message"] == "Fine"
    assert "checks" not in first["t"][0]
    assert first["n"] == []
    assert histories(tmp_path, "folder", [task, never], 10) == first
    assert sorted(read) == ["n", "t"]

    write_run(
        tmp_path, "t", "02", "s2", [record("s2", "2026-05-02T04:00", "error", {"error": "B"})]
    )
    again = {**task, "state": "error", "last_run_session_id": "s2", "last_run_date": "2"}
    assert histories(tmp_path, "folder", [again], 10)["t"][0]["error"] == "B"
    # Another person may see fewer tasks: only the asked ones come back.
    assert list(histories(tmp_path, "folder", [never], 10)) == ["n"]


def test_a_result_that_is_not_logged_yet_is_not_kept(tmp_path):
    write_run(tmp_path, "t", "01", "s1", [record("s1", "2026-05-01T04:00", "scheduled")])
    task = {"laui": "t", "state": "success", "last_run_session_id": "s1", "last_run_date": "1"}
    first = histories(tmp_path, "f", [task], 10)["t"][0]
    assert (first["state"], first["error"]) == ("success", None)
    output = {"error": "Late"}
    write_run(tmp_path, "t", "01", "s1", [record("s1", "2026-05-01T04:00", "success", output)])
    assert histories(tmp_path, "f", [task], 10)["t"][0]["error"] == "Late"
