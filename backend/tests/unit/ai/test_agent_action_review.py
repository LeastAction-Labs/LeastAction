# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Reviewing a queued agent action: the link sent to reviewers, the change request
that goes back to the agent, and who can see a card's conversations."""

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId

from src.common.exceptions import ConflictError, InvalidArgumentError
from src.core.am.api_request import GetThreadsRequest
from src.core.am.celery.schema import ActionContext
from src.core.am.celery.tasks import registry
from src.core.am.mcp.action.store import approval_url
from src.core.am.mcp.client import AMMCPClient
from src.core.api.routes import agent_action as route
from src.core.api.routes import thread as thread_route
from src.core.catalog.api_request import SearchItemsFilter

ACTION = "6a0000000000000000000001"
THREAD = "6a0000000000000000000002"
WIKI = "6a0000000000000000000003"
USER = "6a0000000000000000000004"


class _Item(SimpleNamespace):
    def model_dump(self):
        return {"item_type": self.item_type, "name": self.name, "status": self.status}


def _action(**over):
    fields = {
        "laui": ACTION, "item_type": "agent_action", "name": "a", "summary": "Run Fix",
        "status": "pending_approval", "thread_laui": THREAD, "source_wiki_laui": WIKI,
    }
    return _Item(**{**fields, **over})


def _resolve(monkeypatch, item, decision, message=None, push=None):
    monkeypatch.setattr(route, "get_user_laui", lambda: USER)
    dispatch = MagicMock(return_value="task")
    monkeypatch.setattr(route, "dispatch_agent_action", dispatch)
    items = MagicMock()
    items.catalog_service.find_item = AsyncMock(return_value=item)
    saved = []
    items.create_item = AsyncMock(side_effect=lambda request: saved.append(request.status))
    manager = MagicMock()
    manager.push_to_thread = push or AsyncMock()
    celery = MagicMock()
    celery.generate_access_token = AsyncMock(return_value="t")
    access = MagicMock()
    access.check_item_edit_access = AsyncMock()

    def run():
        return asyncio.run(
            route.approve_agent_action(
                route.AgentActionRequest(
                    agent_action_laui=ACTION, decision=decision, message=message
                ),
                items, celery, access, manager,
            )
        )

    return run, saved, manager, dispatch


def test_change_request_declines_and_goes_back_to_the_conversation(monkeypatch):
    run, saved, manager, dispatch = _resolve(monkeypatch, _action(), "reject", " use LEFT JOIN ")
    assert run()["status"] == "rejected"
    assert saved == ["rejected"]
    push = manager.push_to_thread.call_args.args[0]
    assert str(push.thread_laui) == THREAD
    assert "Requested change: use LEFT JOIN" in push.prompt
    assert WIKI in push.prompt
    dispatch.assert_not_called()


def test_undelivered_change_request_leaves_the_action_pending(monkeypatch):
    run, saved, _, _ = _resolve(
        monkeypatch, _action(), "reject", "x", push=AsyncMock(side_effect=RuntimeError("redis"))
    )
    with pytest.raises(RuntimeError):
        run()
    assert saved == ["rejected", "pending_approval"]


def test_plain_reject_does_not_wake_the_agent(monkeypatch):
    run, _, manager, dispatch = _resolve(monkeypatch, _action(), "reject")
    run()
    manager.push_to_thread.assert_not_called()
    dispatch.assert_not_called()


def test_approve_dispatches_the_captured_call(monkeypatch):
    run, saved, manager, dispatch = _resolve(monkeypatch, _action(), "approve")
    run()
    assert saved == ["executing"]
    dispatch.assert_called_once()
    manager.push_to_thread.assert_not_called()


def test_invalid_change_requests_are_refused(monkeypatch):
    with pytest.raises(InvalidArgumentError):
        _resolve(monkeypatch, _action(), "approve", "but change this")[0]()
    with pytest.raises(ConflictError):
        _resolve(monkeypatch, _action(thread_laui=None), "reject", "x")[0]()
    with pytest.raises(ConflictError):
        _resolve(monkeypatch, _action(status="done"), "reject", "x")[0]()


def test_approval_url(monkeypatch):
    monkeypatch.setenv("APP_PUBLIC_URL", "https://la.example.com/")
    assert approval_url(ACTION) == f"https://la.example.com/agents?action={ACTION}"
    assert approval_url(None) is None


def _mcp_client(queued):
    ctx = ActionContext(agent_task_laui=USER)
    cfg = SimpleNamespace(api_client_base_url="http://backend:8000/api/v1")
    client = AMMCPClient("token", cfg, MagicMock(), action_ctx=ctx)
    client._client = MagicMock()
    client._client.call_tool = AsyncMock()
    client._actions = MagicMock()
    client._actions.open_pending = AsyncMock(return_value=queued)
    return client


def test_agent_gets_the_review_link_for_a_queued_action():
    client = _mcp_client({"laui": ACTION})
    out = asyncio.run(client.call("run_action", {}))
    assert f"/agents?action={ACTION}" in out
    client._client.call_tool.assert_not_called()


def test_agent_is_told_when_queueing_failed():
    out = asyncio.run(_mcp_client(None).call("run_action", {}))
    assert "Could not queue" in out


def _list_threads(monkeypatch, **request):
    monkeypatch.setattr(thread_route, "get_user_laui", lambda: USER)
    service = MagicMock()
    service.get_threads = AsyncMock(return_value=[])
    access = MagicMock()
    access.check_item_view_access = AsyncMock()
    asyncio.run(thread_route.list_threads(GetThreadsRequest(**request), service, access))
    return service.get_threads.call_args.kwargs["filter"].model_dump(exclude_unset=True), access


def test_card_threads_are_filtered_by_card_for_anyone_who_can_view_it(monkeypatch):
    used, access = _list_threads(monkeypatch, wiki_laui=WIKI)
    assert {k: str(v) for k, v in used.items()} == {"source_wiki_laui": WIKI}
    access.check_item_view_access.assert_awaited_once_with(WIKI, USER)


def test_agent_history_stays_limited_to_the_caller(monkeypatch):
    used, _ = _list_threads(monkeypatch, agent_task_laui=ACTION)
    assert str(used["calling_user_laui"]) == USER


def _replay(monkeypatch, call):
    record = {
        "laui": ACTION, "item_type": "agent_action", "name": "a", "parent_laui": ObjectId(WIKI),
        "status": "executing", "tool_name": "run_action", "summary": "Run Fix",
        "call_args": '{"x": 1}', "created_at": datetime.now(UTC),
    }
    api = MagicMock()
    api.get_item = AsyncMock(return_value=SimpleNamespace(model_dump=lambda: record))
    api.create_item = AsyncMock()
    monkeypatch.setattr(registry, "get_am_config", lambda: None)
    mcp = MagicMock()
    mcp.return_value.__aenter__ = AsyncMock(return_value=SimpleNamespace(call=call))
    mcp.return_value.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr("src.core.am.mcp.client.AMMCPClient", mcp)
    asyncio.run(registry._run_agent_action(ACTION, "token", api))
    saved = api.create_item.call_args.args[1]
    json.dumps(saved)  # it is posted as JSON
    return saved


def test_outcome_of_an_approved_action_is_recorded(monkeypatch):
    saved = _replay(monkeypatch, AsyncMock(return_value='{"result": true}'))
    assert saved["status"] == "done"
    assert "created_at" not in saved


def test_replay_that_cannot_start_is_recorded_as_failed(monkeypatch):
    saved = _replay(monkeypatch, AsyncMock(side_effect=ConnectionError("no mcp")))
    assert saved["status"] == "failed"
    assert "no mcp" in saved["result_summary"]


def test_link_filters_match_ids_stored_as_string_or_objectid():
    # agent_action stores thread_laui as a string; doc_wiki stores team_laui as an ObjectId.
    used = SearchItemsFilter(
        item_type="agent_action", thread_laui=THREAD, parent_laui=WIKI
    ).get_item_filters
    assert used["thread_laui"] == {"$in": [ObjectId(THREAD), THREAD]}
    assert used["parent_laui"] == ObjectId(WIKI)
