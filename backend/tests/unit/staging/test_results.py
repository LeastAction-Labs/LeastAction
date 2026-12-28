# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The rules that decide which run and which validation results belong to a commit."""

import pytest

from src.core.staging.results import History, Jobs, StageData, StageResults

# c1 <- c2 <- c3 on beta
GRAPH = {"c3": ["c2"], "c2": ["c1"], "c1": []}
SYNCS = [{"commit": f"c{day}", "at": f"2026-05-0{day}T00:05:00Z"} for day in (1, 2, 3)]


def run(id_, sha, day, state="succeeded", orders="succeeded", **changes):
    """A run on a day at 04:00; the orders job is done at 04:10 and the run ends at 05:00."""
    at = f"2026-05-0{day}T"
    jobs = {
        "x.orders": [orders, f"{at}04:05:00Z", f"{at}04:10:00Z"],
        "x.items": ["succeeded", None, None],
    }
    return {
        "id": id_,
        "commit": sha,
        "state": state,
        "scheduled": True,
        "start": f"{at}04:00:00Z",
        "end": f"{at}05:00:00Z",
        "jobs": jobs,
        **changes,
    }


def past(start, state="success"):
    return {"start": start, "state": state, "error": None, "message": None}


def validation(*runs, step="x.orders", commit="c1", **changes):
    return {"name": "orders", "step": step, "commit": commit, "runs": list(runs), **changes}


def results(runs=(), validations=(), graph=GRAPH, **stage):
    def jobs_of(run):
        return Jobs(complete=True, total=len(run["jobs"]), index=run["jobs"])

    data = {"has_runs": True, "runs_known": True, "released": "c3", "syncs": SYNCS}
    return StageResults(
        History(graph),
        StageData(
            **{
                **data,
                "runs": list(runs),
                "validations": list(validations),
                "jobs_of": jobs_of,
                **stage,
            }
        ),
    )


def status(sha, runs=(), validations=(), **stage):
    return results(runs, validations, **stage).of_commit(sha)["status"]


def state(sha, runs=(), validations=(), **stage):
    found = results(runs, validations, **stage)
    return found.validate_all(sha, found.find_run(sha))[0]


PASSED = validation(past("2026-05-04T04:11:00Z"))


def test_history_includes_merged_commits():
    assert History({"m": ["a", "b"], "a": ["r"], "b": ["r"]}).of("m") == {"m", "a", "b", "r"}


def test_a_commit_without_its_own_run_is_shown_with_the_run_of_the_next_commit():
    found = results([run("2", "c3", 4), run("1", "c2", 3)])
    assert found.find_run("c1")["id"] == "1"
    assert found.find_run("c3")["id"] == "2"
    assert found.of_commit("c1")["included_in"] == "c2"
    assert found.of_commit("c2")["included_in"] is None


def test_the_latest_run_of_the_same_commit_is_used():
    assert results([run("2", "c3", 5), run("1", "c3", 4)]).find_run("c3")["id"] == "2"


def test_before_a_run():
    assert status("c3", released="c2") == "not_compiled"
    assert status("c2", released="c2") == "waiting"
    # Not every service tells which commit comes next.
    assert status("c3", released=None) == "waiting"
    assert status("c2", runs_known=False) == "unknown"


def test_validated_only_when_the_run_and_every_validation_succeeded():
    runs = [run("1", "c3", 4)]
    assert status("c3", runs, [PASSED]) == "validated"
    assert status("c3", runs, [PASSED, validation(name="items")]) == "in_progress"
    assert status("c3", runs) == "no_validations"
    assert status("c3", [run("1", "c3", 4, state="failed")], [PASSED]) == "failed"


def test_a_validation_can_pass_while_the_run_goes_on():
    runs = [run("1", "c3", 4, state="running", end=None)]
    assert state("c3", runs, [PASSED])["state"] == "passed"
    assert status("c3", runs, [PASSED]) == "running"


def test_numbers_wait_until_the_jobs_are_read():
    found = results([run("1", "c3", 4)], [PASSED], jobs_of=lambda _: Jobs()).of_commit("c3")
    assert (found["status"], found["complete"]) == ("counting", False)
    assert found["jobs"] is None
    assert found["validations"] is None


def test_counts():
    failed = validation(past("2026-05-04T04:11:00Z", "error"))
    found = results([run("1", "c3", 4)], [PASSED, PASSED, failed]).of_commit("c3")
    assert found["validations"] == {"total": 3, "counts": {"passed": 2, "failed": 1}}
    assert found["status"] == "failed"


def test_a_validation_from_before_the_step_was_done_does_not_count():
    early = validation(past("2026-05-04T04:09:00Z"))
    assert state("c3", [run("1", "c3", 4)], [early])["state"] == "waiting"


def test_results_after_the_next_run_belong_to_the_next_commit():
    runs = [run("2", "c3", 4), run("1", "c2", 3)]
    both = validation(past("2026-05-04T04:11:00Z", "error"), past("2026-05-03T04:11:00Z"))
    assert status("c3", runs, [both]) == "failed"
    assert status("c2", runs, [both]) == "validated"


def test_a_changed_validation_must_run_after_it_was_synced():
    changed = validation(past("2026-05-04T04:11:00Z"), commit="c3")
    late = [{"commit": "c3", "at": "2026-05-04T06:00:00Z"}]
    assert status("c3", [run("1", "c3", 4)], [changed], syncs=late) == "in_progress"


@pytest.mark.parametrize(
    ("orders", "expected", "reason"),
    [
        ("running", "waiting", "waits for x.orders"),
        ("failed", "blocked", "blocked by x.orders, which failed"),
        ("skipped", "blocked", "blocked by x.orders, which was skipped"),
        ("succeeded", "waiting", "starts soon"),
    ],
)
def test_step_states(orders, expected, reason):
    found = state("c3", [run("1", "c3", 4, orders=orders)], [validation()])
    assert (found["state"], found["reason"]) == (expected, reason)


def test_a_step_that_is_not_in_the_run():
    assert "not in the run" in state("c3", [run("1", "c3", 4, jobs={})], [validation()])["reason"]


def test_not_synced_removed_and_broken_files():
    runs = [run("1", "c3", 4)]
    assert "not synced" in state("c3", runs, [PASSED], syncs=SYNCS[:2])["reason"]
    assert status("c3", runs, [validation(removed=True)]) == "no_validations"
    broken = [{"path": "a", "error": "No header", "commit": "c3"}]
    assert status("c3", runs, [PASSED], file_errors=broken) == "in_progress"


def test_a_small_run_started_by_hand_does_not_validate_a_commit():
    scheduled = run("0", "c1", 2)
    full = run("1", "c3", 4, scheduled=False)
    small = {**full, "jobs": {"x.orders": full["jobs"]["x.orders"]}}
    assert status("c3", [small, scheduled], [PASSED]) == "in_progress"
    assert status("c3", [full, scheduled], [PASSED]) == "validated"


def test_after_a_merge_a_changed_validation_must_run_after_the_sync_of_the_merge():
    changed = validation(past("2026-05-04T04:11:00Z"), commit="m")

    def prod(at):
        return results(
            [run("1", "m", 4)],
            [changed],
            graph={**GRAPH, "m": ["c1", "c3"]},
            syncs=[{"commit": "m", "at": at}],
        ).of_commit("c3")

    assert prod("2026-05-03T12:00:00Z")["status"] == "validated"
    assert prod("2026-05-03T12:00:00Z")["included_in"] == "m"
    assert prod("2026-05-04T06:00:00Z")["status"] == "in_progress"


def test_a_run_without_a_commit_belongs_to_what_was_synced_when_it_started():
    found = results([run("1", None, 2)], [validation(past("2026-05-02T04:11:00Z"))])
    assert found.of_commit("c2")["status"] == "validated"
    assert found.of_commit("c2")["included_in"] is None


def test_without_a_pipeline_a_validation_counts_after_its_sync():
    after = validation(past("2026-05-03T00:06:00Z"), step=None)
    before = validation(past("2026-05-03T00:04:00Z"), step=None)
    assert status("c3", validations=[after], has_runs=False) == "validated"
    assert status("c3", validations=[before], has_runs=False) == "in_progress"
