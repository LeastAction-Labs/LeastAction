"""Design-doc step gating: steps keep their state across revisions, are approved in
order by a person, and only the run executing an approved step may report it."""

import asyncio

import pytest

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from bson import ObjectId

from src.core.am.wiki.service import WikiService

DOC = """# Plan

## Context
why

## Step 1: Load to **Postgres**
load raw_events

```mermaid
flowchart LR; a-->b
```

## Step 2: Facts & dims
build them
"""


svc = WikiService.__new__(WikiService)


def test_merge_steps_keeps_state_and_adds_pending():
    old = [{"id": "s1", "title": "Step 1: Load to Postgres", "status": "done", "result": "ok"}]
    out = svc.merge_steps(
        old,
        [
            "step 1: load to  postgres",
            {"title": "Step 2: Facts & dims", "agent_laui": "a2"},
            "Step 2: facts & dims",
        ],
    )
    assert [s["id"] for s in out] == ["s1", "s2"]
    assert out[0]["status"] == "done" and out[0]["result"] == "ok"
    assert out[1] == {
        "id": "s2",
        "title": "Step 2: Facts & dims",
        "status": "pending",
        "agent_laui": "a2",
    }


def test_step_section_matches_rendered_title():
    sec = svc.step_section(DOC, "Step 1: Load to Postgres")
    assert sec.startswith("load raw_events") and "mermaid" in sec and "build them" not in sec
    assert svc.step_section(DOC, "Step 2: Facts & dims") == "build them"
    assert svc.step_section(DOC, "nope") == ""


def test_sequential_gate():
    steps = [
        {"id": "s1", "title": "A", "status": "pending"},
        {"id": "s2", "title": "B", "status": "pending"},
    ]
    with pytest.raises(ValueError, match="waiting on"):
        svc.check_approvable(steps, "s2", set())
    assert svc.check_approvable(steps, "s1", set()) == 0
    with pytest.raises(ValueError, match="change request"):
        svc.check_approvable(steps, "s1", {"a"})
    steps[0]["status"] = "done"
    assert svc.check_approvable(steps, "s2", set()) == 1
    steps[1]["status"] = "running"
    with pytest.raises(ValueError, match="running"):
        svc.check_approvable(steps, "s2", set())
    assert svc.check_approvable(steps, "s2", set(), thread_terminal=True) == 1


def test_report_step_only_by_the_running_step_thread():
    steps = [{"id": "s1", "title": "A", "status": "pending"}]
    with pytest.raises(ValueError, match="approved"):
        svc.report_step(steps, "A", "done", "x", "t1")  # agent can't self-approve
    steps[0].update(status="running", thread_laui="t1")
    with pytest.raises(ValueError, match="agent run"):
        svc.report_step(steps, "A", "done", "x", "")  # not from an agent run
    with pytest.raises(ValueError, match="another run"):
        svc.report_step(steps, "A", "done", "x", "t9")
    out = svc.report_step(steps, "a", "failed", "load errored", "t1")
    assert (
        out[0]["status"] == "failed"
        and out[0]["result"] == "load errored"
        and out[0]["finished_at"]
    )
    assert steps[0]["status"] == "running"  # input untouched


def test_report_step_advances_or_unqueues_approved_steps():
    steps = [
        {"id": "s1", "title": "A", "status": "running", "thread_laui": "t"},
        {"id": "s2", "title": "B", "status": "approved", "thread_laui": "t"},
        {"id": "s3", "title": "C", "status": "approved", "thread_laui": "t"},
    ]
    with pytest.raises(ValueError, match="already approved"):
        svc.check_approvable(steps, "s2", set())
    out = svc.report_step(steps, "A", "done", "ok", "t")
    assert [s["status"] for s in out] == ["done", "running", "approved"]
    out = svc.report_step(out, "B", "failed", "boom", "t")
    assert [s["status"] for s in out] == ["done", "failed", "pending"] and out[2][
        "approved_by"
    ] is None


WIKI, VERSION = str(ObjectId()), str(ObjectId())


def _service(card: dict, version: dict, crs: list) -> tuple[WikiService, list]:
    """A WikiService over an in-memory card + latest version; returns what it saved."""
    written: list = []

    def _item(data):
        return SimpleNamespace(item_type=data.get("item_type"), model_dump=lambda: dict(data))

    async def find_item(laui):
        return _item(card if str(laui) == WIKI else version)

    async def create_item(request):
        written.append(request.model_dump())
        return SimpleNamespace(item_laui=WIKI)

    svc = WikiService.__new__(WikiService)
    svc.item_orchestrator = MagicMock()
    svc.item_orchestrator.catalog_service.find_item = AsyncMock(side_effect=find_item)
    svc.item_orchestrator.get_items = AsyncMock(return_value={"items": [{"item": c} for c in crs]})
    svc.item_orchestrator.create_item = AsyncMock(side_effect=create_item)
    return svc, written


def test_approve_step_marks_running_and_builds_prompt(monkeypatch):
    monkeypatch.setattr("src.core.am.wiki.service.log_info", lambda *a, **k: None)
    card = {
        "item_type": "doc_wiki",
        "name": "plan",
        "parent_laui": "f",
        "assigned_agent_laui": "ag",
        "latest_version_laui": VERSION,
        "steps": [
            {
                "id": "s1",
                "title": "Step 1: Load to Postgres",
                "status": "done",
                "result": "loaded 120 rows",
                "thread_laui": "t1",
            },
            {"id": "s2", "title": "Step 2: Facts & dims", "status": "pending"},
        ],
    }
    svc, written = _service(
        card,
        {"item_type": "doc_wiki", "body": DOC, "revision": 3},
        [{"anchor": "Step 2: Facts & dims", "status": "addressed"}],
    )

    run = asyncio.run(svc.approve_step(ObjectId(WIKI), "s2", "u1"))
    assert run["agent_laui"] == "ag"
    s2 = written[0]["steps"][1]
    assert s2["status"] == "running" and s2["approved_by"] == "u1" and s2["approved_revision"] == 3
    p = run["prompt"]
    assert (
        "STEP 2 of 2" in p
        and "build them" in p
        and "loaded 120 rows" in p
        and f'wiki_laui="{WIKI}"' in p
    )


def test_approve_is_refused_while_a_change_request_is_open(monkeypatch):
    monkeypatch.setattr("src.core.am.wiki.service.log_info", lambda *a, **k: None)
    card = {
        "item_type": "doc_wiki",
        "name": "plan",
        "assigned_agent_laui": "ag",
        "steps": [{"id": "s1", "title": "Step 1: Load to Postgres", "status": "pending"}],
    }
    svc, written = _service(
        card, {}, [{"anchor": "Step 1: Load to **Postgres**", "status": "open"}]
    )
    with pytest.raises(ValueError, match="change request"):
        asyncio.run(svc.approve_step(ObjectId(WIKI), "s1", "u1"))
    assert written == []


def test_approve_all_remaining_queues_later_steps(monkeypatch):
    monkeypatch.setattr("src.core.am.wiki.service.log_info", lambda *a, **k: None)
    card = {
        "item_type": "doc_wiki",
        "name": "plan",
        "parent_laui": "f",
        "assigned_agent_laui": "ag",
        "latest_version_laui": VERSION,
        "steps": [
            {"id": "s1", "title": "Step 1: Load to Postgres", "status": "pending"},
            {"id": "s2", "title": "Step 2: Facts & dims", "status": "pending"},
        ],
    }
    svc, written = _service(card, {"item_type": "doc_wiki", "body": DOC, "revision": 1}, [])

    run = asyncio.run(svc.approve_step(ObjectId(WIKI), "s1", "u1", all_remaining=True))
    assert run["step_ids"] == ["s1", "s2"]
    assert [s["status"] for s in written[0]["steps"]] == ["running", "approved"]
    p = run["prompt"]
    assert "2 approved steps" in p and "load raw_events" in p and "build them" in p and "STOP" in p
