# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import asyncio
import copy
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from src.core.task.action import job_copies
from src.core.task.action.job_copies import JobCopies, JobsView


class FakeCursor(list):
    def sort(self, key, _):
        return FakeCursor(sorted(self, key=lambda doc: doc[key]))

    async def __aiter__(self):
        for doc in list.__iter__(self):
            yield copy.deepcopy(doc)


class FakeCollection:
    """Only the MongoDB calls that JobCopies uses."""

    def __init__(self):
        self.docs = {}

    async def find_one(self, query):
        return copy.deepcopy(self.docs.get(query["_id"]))

    def find(self, query):
        return FakeCursor(
            d for d in self.docs.values() if d.get("copy") == query["copy"] and "part" in d
        )

    async def update_one(self, query, change, upsert=False):
        doc = self.docs.get(query["_id"])
        lease = (doc or {}).get("lease")
        free = "lease" not in query or not lease or lease <= query["lease"]["$not"]["$gt"]
        if doc and not free:
            raise DuplicateKeyError("lease")
        self.docs.setdefault(query["_id"], {"_id": query["_id"]}).update(change["$set"])

        class Done:
            matched_count, upserted_id = 1, None

        return Done()

    async def find_one_and_update(self, query, change):
        before = copy.deepcopy(self.docs.get(query["_id"]))
        self.docs[query["_id"]].update(change["$set"])
        return before

    async def update_many(self, query, change):
        for doc in self.docs.values():
            if doc.get("copy") == query["copy"] and "part" in doc:
                doc.update(change["$set"])

    async def insert_many(self, docs):
        self.docs.update({doc["_id"]: copy.deepcopy(doc) for doc in docs})


def job(name, state="succeeded"):
    return {"name": name, "state": state, "start": None, "end": None, "error": None, "url": None}


class Service:
    def __init__(self, jobs, state="succeeded", page=2):
        self.jobs, self.state, self.page = jobs, state, page
        self.calls, self.error, self.delay = 0, None, 0

    async def __call__(self, token):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        start = int(token or 0)
        end = start + self.page
        return {
            "state": self.state,
            "final": self.state != "running",
            "items": self.jobs[start:end],
            "next_page_token": str(end) if end < len(self.jobs) else None,
        }


@pytest.fixture
def copies(monkeypatch):
    monkeypatch.setattr(job_copies, "log_error", lambda *_: None)
    return JobCopies({"run_job_copies": FakeCollection()})


JOBS = [job("d"), job("b", "failed"), job("a"), job("c", "running"), job("e", "skipped")]


@pytest.mark.asyncio
async def test_every_page_is_read_once_and_shown_problems_first(copies):
    service = Service(JOBS)
    first = await copies.read("k", service, JobsView(limit=2))
    assert first["complete"]
    assert [item["name"] for item in first["items"]] == ["b", "c"]
    assert first["counts"] == {"failed": 1, "running": 1, "skipped": 1, "succeeded": 2}
    second = await copies.read("k", service, JobsView(limit=2, page_token=first["next_page_token"]))
    third = await copies.read("k", service, JobsView(limit=2, page_token=second["next_page_token"]))
    assert [item["name"] for item in second["items"] + third["items"]] == ["e", "a", "d"]
    assert third["next_page_token"] is None
    assert service.calls == 3  # three pages of two, for all requests together


@pytest.mark.asyncio
async def test_filters_and_search(copies):
    service = Service([job("shop.orders"), job("shop.items", "failed"), job("hr.staff")])
    found = await copies.read("k", service, JobsView(search=" SHOP ", states=["succeeded"]))
    assert [item["name"] for item in found["items"]] == ["shop.orders"]
    # The counts of the other filters stay visible.
    assert (found["total"], found["counts"]) == (1, {"failed": 1, "succeeded": 1})


@pytest.mark.asyncio
async def test_a_running_run_is_read_again_after_a_minute_and_a_finished_one_is_not(
    copies, monkeypatch
):
    service = Service(JOBS, state="running", page=10)
    await copies.read("k", service, JobsView())
    await copies.read("k", service, JobsView())
    assert service.calls == 1
    monkeypatch.setattr(job_copies, "REFRESH", timedelta(0))
    service.state = "succeeded"
    assert (await copies.read("k", service, JobsView()))["state"] == "succeeded"
    await copies.read("k", service, JobsView())
    assert service.calls == 2


@pytest.mark.asyncio
async def test_a_copy_from_before_the_run_ended_is_read_again(copies):
    service = Service(JOBS, state="running", page=10)
    await copies.read("k", service, JobsView())
    ended = datetime.now(UTC)
    await copies.read("k", service, JobsView(ended=ended))
    assert service.calls == 2
    await copies.read("k", service, JobsView(ended=ended))
    assert service.calls == 2


@pytest.mark.asyncio
async def test_many_people_at_once_share_one_reading(copies):
    service = Service(JOBS, page=10)
    service.delay = 0.05
    found = await asyncio.gather(*[copies.read("k", service, JobsView()) for _ in range(20)])
    assert service.calls == 1
    assert all(answer["complete"] for answer in found)


@pytest.mark.asyncio
async def test_a_slow_service_does_not_block_the_page(copies):
    service = Service(JOBS, page=10)
    service.delay = 0.3
    early = await copies.read("k", service, JobsView(wait=0))
    assert not early["complete"]
    assert early["items"] == []
    assert (await copies.read("k", service, JobsView(wait=2)))["complete"]
    assert service.calls == 1


@pytest.mark.asyncio
async def test_an_error_is_reported_and_the_old_copy_kept(copies, monkeypatch):
    service = Service(JOBS, state="running", page=10)
    await copies.read("k", service, JobsView())
    monkeypatch.setattr(job_copies, "REFRESH", timedelta(0))
    service.error = ValueError("The service is down")
    found = await copies.read("k", service, JobsView())
    assert found["error"] == "The service is down"
    assert found["total"] == 5
    await copies.read("k", service, JobsView())
    assert service.calls == 2  # not asked again right away

    broken = Service([], page=10)
    broken.error = ValueError("No access")
    found = await copies.read("other", broken, JobsView())
    assert (found["complete"], found["error"]) == (False, "No access")


@pytest.mark.asyncio
async def test_the_index_is_only_sent_when_it_changed(copies):
    service = Service(JOBS)
    first = await copies.read("k", service, JobsView(limit=0, index=True))
    assert first["index"]["b"] == ["failed", None, None]
    assert first["items"] == []
    again = await copies.read("k", service, JobsView(index=True, known=first["copy"]))
    assert "index" not in again


@pytest.mark.asyncio
async def test_a_list_that_never_ends_is_stopped(copies):
    async def loop(_):
        return {"state": "running", "final": False, "items": [job("a")], "next_page_token": "x"}

    found = await copies.read("k", loop, JobsView())
    assert "does not end" in found["error"]


@pytest.mark.asyncio
async def test_copies_expire(copies):
    await copies.read("k", Service(JOBS), JobsView())
    expected = datetime.now(UTC) + job_copies.KEEP
    for doc in copies.collection.docs.values():
        assert abs((doc["expires_at"] - expected).total_seconds()) < 120


def test_pages_are_limited():
    with pytest.raises(ValidationError):
        JobsView(limit=101)
    with pytest.raises(ValidationError):
        JobsView(page_token="abc")
