# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""LeastAction's own copy of the jobs of a pipeline run.

A run can have thousands of jobs, and services only return them page by page, without counts or
filters. The first request for a run collects every page once. Counts, filters, search and the
wait check of validations are then answered from the copy. A finished run is never read again,
and a running one at most once a minute, however many people and validations ask.
"""

import asyncio
import uuid
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from pymongo.errors import DuplicateKeyError

from src.common.exceptions import UnprocessableEntityError
from src.common.logger.logger import log_error
from src.core.db.types import MongoDatabase
from src.core.task.action.output_formats import State

MAX_PAGE = 100
REFRESH = timedelta(minutes=1)
RETRY = timedelta(seconds=15)
LEASE = timedelta(seconds=60)
KEEP = timedelta(days=30)
PART = 1000
MAX_JOBS = 100_000
# Problems first.
ORDER = ["failed", "cancelled", "running", "pending", "skipped", "succeeded"]

ReadPage = Callable[[str | None], Awaitable[dict[str, Any]]]


class JobsView(BaseModel):
    """Which part of a run's jobs a request wants."""

    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=50, ge=0, le=MAX_PAGE)
    page_token: str | None = Field(default=None, pattern=r"^\d{1,9}$")
    states: list[State] = Field(default_factory=list)
    search: str = Field(default="", max_length=200)
    # Adds {name: [state, start, end]} of every job, for LeastAction's own use. It is left out
    # when the copy is still the one from `known`.
    index: bool = False
    known: str | None = None
    # When the run ended, if that is known. An older copy is then read again without waiting for
    # the minute to pass.
    ended: AwareDatetime | None = None
    # How long to wait for a copy that is being collected.
    wait: float = Field(default=2, ge=0, le=15)


class JobCopies:
    def __init__(self, db: MongoDatabase):
        self.collection = db["run_job_copies"]
        self._memory: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
        self._tasks: set[asyncio.Task] = set()

    async def create_indexes(self) -> None:
        await self.collection.create_index("expires_at", expireAfterSeconds=0)
        await self.collection.create_index("copy")

    async def read(self, key: str, read_page: ReadPage, view: JobsView) -> dict[str, Any]:
        head = await self._current(key, read_page, view.wait, view.ended)
        copy = (head or {}).get("copy")
        jobs = await self._jobs(copy) if copy else []
        words = view.search.strip().lower()
        found = [job for job in jobs if words in job["name"].lower()] if words else jobs
        counts = Counter(job["state"] for job in found)
        if view.states:
            found = [job for job in found if job["state"] in view.states]
        start = int(view.page_token or 0)
        end = start + view.limit
        result = {
            # False while the first copy is being collected: numbers are not known yet.
            "complete": bool(copy),
            "state": (head or {}).get("state"),
            "read_at": _text((head or {}).get("read_at")),
            "error": (head or {}).get("error"),
            "copy": copy,
            "counts": dict(counts),
            "total": len(found),
            "items": found[start:end],
            "next_page_token": str(end) if view.limit and end < len(found) else None,
        }
        if view.index and copy != view.known:
            result["index"] = {
                job["name"]: [job["state"], job["start"], job["end"]] for job in jobs
            }
        return result

    async def _current(
        self, key: str, read_page: ReadPage, wait: float, ended: datetime | None
    ) -> dict[str, Any] | None:
        head = await self.collection.find_one({"_id": key})
        if _is_fresh(head, ended):
            return head
        if await self._take_lease(key):
            task = asyncio.create_task(self._collect(key, read_page))
            self._tasks.add(task)  # keeps a reference, so it is not garbage collected
            task.add_done_callback(self._tasks.discard)
        deadline = asyncio.get_running_loop().time() + wait
        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.1)
            head = await self.collection.find_one({"_id": key})
            if _is_fresh(head, ended):
                break
        return head

    async def _take_lease(self, key: str) -> bool:
        """Only one process collects a run at a time."""
        now = datetime.now(UTC)
        try:
            done = await self.collection.update_one(
                {"_id": key, "lease": {"$not": {"$gt": now}}},
                {"$set": {"lease": now + LEASE, "expires_at": now + KEEP}},
                upsert=True,
            )
        except DuplicateKeyError:
            return False
        return bool(done.matched_count or done.upserted_id)

    async def _collect(self, key: str, read_page: ReadPage) -> None:
        # A rejected answer waits a little before the service is asked again.
        update: dict[str, Any] = {"lease": None}
        try:
            jobs: list[dict[str, Any]] = []
            first, token, seen = None, None, set()
            while True:
                page = await read_page(token)
                first = first or page
                jobs += page["items"]
                token = page["next_page_token"]
                if not token:
                    break
                if token in seen or len(jobs) > MAX_JOBS:
                    raise UnprocessableEntityError(message="The run's list of jobs does not end")
                seen.add(token)
                await self.collection.update_one(
                    {"_id": key}, {"$set": {"lease": datetime.now(UTC) + LEASE}}
                )
            jobs.sort(key=lambda job: (ORDER.index(job["state"]), job["name"]))
            update |= {
                "copy": await self._save(jobs),
                "state": first["state"],
                "final": first["final"],
                "read_at": datetime.now(UTC),
                "error": None,
                "failed_at": None,
            }
        except Exception as e:
            message = getattr(e, "message", None) or str(e) or type(e).__name__
            detail = getattr(e, "detail", None)
            log_error("api", "JobCopies", "collect", f"{message} {detail or ''}")
            update |= {
                "error": " ".join(str(part) for part in (message, detail) if part)[:1000],
                "failed_at": datetime.now(UTC),
            }
        before = await self.collection.find_one_and_update({"_id": key}, {"$set": update})
        old = (before or {}).get("copy")
        if old and "copy" in update:
            # A moment later, for requests that are just reading it.
            await self.collection.update_many(
                {"copy": old, "part": {"$exists": True}},
                {"$set": {"expires_at": datetime.now(UTC) + REFRESH}},
            )

    async def _save(self, jobs: list[dict[str, Any]]) -> str:
        copy, expires = uuid.uuid4().hex, datetime.now(UTC) + KEEP + REFRESH
        parts = [
            {
                "_id": f"{copy}/{start // PART}",
                "copy": copy,
                "part": start // PART,
                "jobs": jobs[start : start + PART],
                "expires_at": expires,
            }
            for start in range(0, len(jobs), PART)
        ]
        if parts:
            await self.collection.insert_many(parts)
        return copy

    async def _jobs(self, copy: str) -> list[dict[str, Any]]:
        if copy in self._memory:
            self._memory.move_to_end(copy)
            return self._memory[copy]
        jobs: list[dict[str, Any]] = []
        async for part in self.collection.find({"copy": copy, "part": {"$exists": True}}).sort(
            "part", 1
        ):
            jobs += part["jobs"]
        self._memory[copy] = jobs
        while len(self._memory) > 16:
            self._memory.popitem(last=False)
        return jobs


def _is_fresh(head: dict[str, Any] | None, ended: datetime | None) -> bool:
    if not head:
        return False
    now = datetime.now(UTC)
    if head.get("failed_at") and now - _utc(head["failed_at"]) < RETRY:
        return True
    if not head.get("copy"):
        return False
    read_at = _utc(head["read_at"])
    if head.get("final"):
        return True
    if ended and ended <= now and read_at < ended:
        return False
    return now - read_at < REFRESH


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _text(value: datetime | None) -> str | None:
    return _utc(value).isoformat() if value else None
