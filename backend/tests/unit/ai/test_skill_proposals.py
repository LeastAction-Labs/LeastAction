# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""An agent may propose a new skill for another agent, but it is only created
when a person approves it (AMMCPClient._propose_skill)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from src.core.am.celery.schema import ActionContext
from src.core.am.mcp.client import AMMCPClient

TARGET = "6a0000000000000000000001"
PROPOSAL = {
    "name": "Orders Contract",
    "item_type": "skill",
    "parent_laui": TARGET,
    "extra_fields": {
        "description": "contract",
        "content": "# Contract: orders",
        "learning_mode": "auto",
    },
}


def _item(data: dict) -> MagicMock:
    item = MagicMock()
    item.model_dump.return_value = data
    return item


def _client(*, action_ctx=None, replay=False, target=None, children=()):
    api = MagicMock()
    api.get_item = AsyncMock(
        return_value=_item(target or {"item_type": "agent_task", "name": "Data Engineer"})
    )
    api.list_children = AsyncMock(return_value=list(children))
    cfg = SimpleNamespace(api_client_base_url="http://backend:8000/api/v1")
    client = AMMCPClient("token", cfg, api, thread_laui=None, action_ctx=action_ctx, replay=replay)
    client._client = MagicMock()
    client._client.call_tool = AsyncMock(return_value=SimpleNamespace(data={"item_laui": "new"}))
    if action_ctx is not None:
        client._actions = MagicMock()
        client._actions.open_pending = AsyncMock(return_value={"status": "pending_approval"})
    return client


def _ctx(mode: str = "automatic") -> ActionContext:
    return ActionContext(agent_task_laui="6a0000000000000000000002", automation_mode=mode)


def test_agent_skill_create_is_queued_never_run():
    # Even an automatic agent cannot create a skill directly.
    client = _client(action_ctx=_ctx("automatic"))
    out = asyncio.run(client.call("create_catalog_item", PROPOSAL))
    assert "queued" in out
    client._client.call_tool.assert_not_called()
    (_, _, tool, args), kwargs = client._actions.open_pending.call_args
    assert tool == "create_catalog_item"
    # learning_mode is forced to suggest so later edits still need review.
    assert args["extra_fields"]["learning_mode"] == "suggest"
    assert "Data Engineer" in kwargs["note"]


def test_existing_skill_is_never_overwritten():
    client = _client(action_ctx=_ctx(), children=[{"name": "Orders Contract", "laui": "x"}])
    out = asyncio.run(client.call("create_catalog_item", PROPOSAL))
    assert "already has a skill" in out
    client._actions.open_pending.assert_not_called()


def test_skill_must_be_for_an_agent():
    client = _client(action_ctx=_ctx(), target={"item_type": "folder.ai", "name": "skills"})
    out = asyncio.run(client.call("create_catalog_item", PROPOSAL))
    assert "must be that agent_task" in out
    client._actions.open_pending.assert_not_called()


def test_approved_replay_creates_the_skill():
    client = _client(replay=True)
    out = asyncio.run(client.call("create_catalog_item", PROPOSAL))
    client._client.call_tool.assert_awaited_once_with("create_catalog_item", PROPOSAL)
    assert "new" in out


def test_skill_create_without_approval_path_stays_blocked():
    client = _client()
    out = asyncio.run(client.call("create_catalog_item", PROPOSAL))
    assert "cannot be used on a skill" in out
    client._client.call_tool.assert_not_called()


def test_skill_refinement_items_stay_blocked_for_agents():
    client = _client(action_ctx=_ctx())
    out = asyncio.run(
        client.call("create_catalog_item", {**PROPOSAL, "item_type": "skill_refinement"})
    )
    assert "cannot be used on a skill" in out
    client._actions.open_pending.assert_not_called()
