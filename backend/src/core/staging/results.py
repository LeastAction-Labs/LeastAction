# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Which pipeline run and which validation results belong to a commit.

No catalog and no service here: the rules work on plain data (tests: test_results.py).
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from src.core.staging.schedule import parse_time

FAILED_STATES = {"error", "fail", "timeout", "cancelled"}
# Problems first, as on the page.
VALIDATION_STATES = ("failed", "blocked", "running", "waiting", "passed")
FOREVER = float("inf")


def seconds(value: str | None) -> float:
    """A time as a number. An unknown time compares as False with everything."""
    return parse_time(value).timestamp() if value else float("nan")


class History:
    """Tells whether one commit includes another."""

    def __init__(self, parents: dict[str, list[str]]):
        self.parents = parents
        self._known: dict[str, set[str]] = {}

    def of(self, sha: str) -> set[str]:
        """The commit itself and everything before it."""
        if sha not in self._known:
            found, open_ = {sha}, [sha]
            while open_:
                for parent in self.parents.get(open_.pop(), []):
                    if parent not in found:
                        found.add(parent)
                        open_.append(parent)
            self._known[sha] = found
        return self._known[sha]


@dataclass
class Jobs:
    """What is known about the jobs of one run. `complete` is False while they are collected."""

    complete: bool = False
    total: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    # {name: [state, start, end]}
    index: dict[str, list[Any]] = field(default_factory=dict)
    error: str | None = None


@dataclass
class StageData:
    # Whether the stage names an action that reports its runs.
    has_runs: bool = False
    # Whether that worked.
    runs_known: bool = False
    runs: list[dict[str, Any]] = field(default_factory=list)
    released: str | None = None
    # Oldest first: {"commit", "at"}.
    syncs: list[dict[str, str]] = field(default_factory=list)
    file_errors: list[dict[str, Any]] = field(default_factory=list)
    validations: list[dict[str, Any]] = field(default_factory=list)
    jobs_of: Callable[[dict[str, Any]], Jobs] = lambda _: Jobs(complete=True)


class StageResults:
    def __init__(self, history: History, stage: StageData):
        self.history = history
        self.stage = stage
        self.runs = [self._with_commit(run) for run in stage.runs]
        self.validations = [v for v in stage.validations if not v.get("removed")]
        self._memo: dict[tuple, list[dict[str, Any]]] = {}
        self._starts = {
            id(v): [(seconds(run["start"]), run) for run in v["runs"]] for v in self.validations
        }

    def _with_commit(self, run: dict[str, Any]) -> dict[str, Any]:
        """A service that knows no commits runs what was synced last when the run started."""
        if run.get("commit"):
            return run
        start = seconds(run.get("start"))
        synced = [sync["commit"] for sync in self.stage.syncs if seconds(sync["at"]) <= start]
        return {**run, "commit": synced[-1] if synced else None}

    # --- Runs

    def is_full(self, run: dict[str, Any]) -> bool:
        """A run started by hand may cover only some jobs, so it must be as large as others."""
        if run["scheduled"]:
            return True
        sizes = [self.stage.jobs_of(r).total for r in self.runs if r["scheduled"]]
        return bool(sizes) and self.stage.jobs_of(run).total >= max(sizes)

    def find_run(self, sha: str) -> dict[str, Any] | None:
        """The latest run of the commit itself, or of the first later commit that had a run."""
        covering = [
            run
            for run in self.runs
            if run["commit"] and run["start"] and sha in self.history.of(run["commit"])
        ]
        covering.sort(key=lambda run: seconds(run["start"]))
        candidates = [run for run in covering if self.is_full(run)] or covering
        own = [run for run in candidates if run["commit"] == sha]
        if own:
            return own[-1]
        return next(
            (r for r in reversed(candidates) if r["commit"] == candidates[0]["commit"]), None
        )

    def next_run(self, run: dict[str, Any]) -> dict[str, Any] | None:
        later = [
            r for r in self.runs if r["scheduled"] and seconds(r["start"]) > seconds(run["start"])
        ]
        return min(later, key=lambda r: seconds(r["start"]), default=None)

    # --- Validations

    def first_sync(self, sha: str) -> dict[str, str] | None:
        """The first sync by the monitor that included this commit."""
        return next((s for s in self.stage.syncs if sha in self.history.of(s["commit"])), None)

    def _came_with(self, changed: str | None, sha: str, sync: str) -> bool:
        """Whether a file version synced at `changed` came with this commit, or by its merge."""
        return bool(changed) and (changed == sync or changed in self.history.of(sha))

    def validate_all(self, sha: str, run: dict[str, Any] | None) -> list[dict[str, Any]]:
        sync = self.first_sync(sha)
        changed = {
            v["commit"]: seconds((self.first_sync(v["commit"]) or {}).get("at"))
            for v in {v.get("commit"): v for v in self.validations}.values()
            if sync and self._came_with(v.get("commit"), sha, sync["commit"])
        }
        # Neighbouring commits mostly share their run, so the work is done once for them.
        key = (run and run["id"], sync and sync["at"], tuple(sorted(changed)))
        if key not in self._memo:
            following = self.next_run(run) if run else None
            self._memo[key] = [
                self._validate(v, sync, changed.get(v.get("commit")), run, following)
                for v in self.validations
            ]
        return self._memo[key]

    def _validate(self, validation, sync, changed_at, run, following) -> dict[str, Any]:
        def result(state: str, reason: str | None = None, found=None) -> dict[str, Any]:
            return {"validation": validation, "state": state, "reason": reason, "run": found}

        if not sync:
            return result("waiting", "not synced from Git yet")
        since, until = seconds(sync["at"]), FOREVER
        step = validation.get("step")
        if self.stage.has_runs:
            if not run:
                return result("waiting", "waits for a run")
            if step:
                jobs = self.stage.jobs_of(run)
                if not jobs.complete:
                    return result("waiting", "the jobs of the run are being read")
                if jobs.error:
                    return result("waiting", "the jobs of the run could not be read")
                if step not in jobs.index:
                    return result("waiting", f"{step} is not in the run")
                state, _, end = jobs.index[step]
                if state in ("pending", "running"):
                    return result("waiting", f"waits for {step}")
                if state != "succeeded":
                    return result("blocked", f"blocked by {step}, which {_was(state)}")
                since = seconds(end)
            elif run["state"] in ("pending", "running"):
                return result("waiting", "waits for the end of the run")
            else:
                since = seconds(run["end"])
            if following:
                # Until the next run rebuilds the step, it still holds this run's data.
                again = self.stage.jobs_of(following).index.get(step) if step else None
                until = seconds((again and again[1]) or following["start"])
            # A changed validation must have been synced before it ran.
            if changed_at is not None and changed_at > since:
                since = changed_at
        for start, found in self._starts[id(validation)]:
            if since <= start < until:
                if found["state"] == "success":
                    return result("passed", None, found)
                if found["state"] in FAILED_STATES:
                    return result("failed", found["error"] or found["message"], found)
                if found["state"] == "running":
                    return result("running", None, found)
        if until != FOREVER:
            return result("waiting", "did not run before the next pipeline run")
        return result("waiting", "starts soon")

    # --- Commits

    def of_commit(self, sha: str) -> dict[str, Any]:
        run = self.find_run(sha) if self.stage.has_runs else None
        result: dict[str, Any] = {
            "run": run,
            "included_in": run["commit"] if run and run["commit"] != sha else None,
            "jobs": None,
            "validations": None,
            "complete": True,
        }
        if self.stage.has_runs and not run:
            released = self.stage.released
            if not self.stage.runs_known:
                status = "unknown"
            elif released and sha not in self.history.of(released):
                status = "not_compiled"
            else:
                status = "waiting"
            return {**result, "status": status}

        if run:
            jobs = self.stage.jobs_of(run)
            result["complete"] = jobs.complete
            if jobs.complete and not jobs.error:
                result["jobs"] = {"total": jobs.total, "counts": jobs.counts}
        counts: Counter = Counter()
        if result["complete"]:
            counts = Counter(found["state"] for found in self.validate_all(sha, run))
            result["validations"] = {"total": counts.total(), "counts": dict(counts)}
        return {**result, "status": self._status(sha, run, counts, result["complete"])}

    def _status(self, sha, run, counts: Counter, complete: bool) -> str:
        if run and run["state"] in ("failed", "cancelled", "skipped"):
            return "failed"
        if counts["failed"] or counts["blocked"]:
            return "failed"
        if run and run["state"] in ("pending", "running"):
            return "running"
        if not complete:
            return "counting"
        # A new validation that could not be created must not go unnoticed.
        sync = self.first_sync(sha)
        if sync and any(
            self._came_with(error.get("commit"), sha, sync["commit"])
            for error in self.stage.file_errors
        ):
            return "in_progress"
        if not counts:
            return "no_validations"
        if counts["passed"] == counts.total() and (not run or self.is_full(run)):
            return "validated"
        return "in_progress"


def _was(state: str) -> str:
    return {"cancelled": "was cancelled", "skipped": "was skipped"}.get(state, state)
