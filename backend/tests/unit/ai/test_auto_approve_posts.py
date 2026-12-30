# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Approved groups: only an exact post to a listed channel skips approval, and an agent
cannot widen the list or get around it."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.am.celery.schema import ActionContext
from src.core.am.mcp.action.auto_approve import approved_groups_prompt, auto_approve_rules
from src.core.am.mcp.client import AMMCPClient

RULE = {
    "action_laui": "act", "connection_laui": "conn", "channel": "C0123ABCD", "label": "#data",
}
POST = {
    "action_laui": "act", "connection_laui": "conn",
    "action_variables": {"channel": "C0123ABCD", "text": "hi"},
}


def _call(name, args, rules=(RULE,), mode="manual_confirmation"):
    ctx = ActionContext(
        agent_task_laui="6a0000000000000000000002",
        automation_mode=mode,
        auto_approve_posts=auto_approve_rules(SimpleNamespace(auto_approve_posts=list(rules))),
    )
    api = MagicMock()
    names = {"act": "SlackPostMessage", "conn": "Team Slack"}
    api.get_item = AsyncMock(
        side_effect=lambda token, laui: SimpleNamespace(
            model_dump=lambda: {"name": names.get(laui), "item_type": "x"}
        )
    )
    cfg = SimpleNamespace(api_client_base_url="http://backend:8000/api/v1")
    client = AMMCPClient("token", cfg, api, action_ctx=ctx)
    client._client = MagicMock()
    client._client.call_tool = AsyncMock(return_value=SimpleNamespace(data={"result": True}))
    client._actions = MagicMock()
    client._actions.open = AsyncMock(return_value={})
    client._actions.close = AsyncMock()
    client._actions.open_pending = AsyncMock(return_value={"laui": "a"})
    return asyncio.run(client.call(name, args)), client


def test_post_to_an_approved_group_runs_and_is_logged():
    _, client = _call("run_action", POST)
    client._client.call_tool.assert_awaited_once_with("run_action", POST)
    client._actions.open.assert_awaited_once()
    client._actions.open_pending.assert_not_called()


def _with(**variables):
    return {**POST, "action_variables": {**POST["action_variables"], **variables}}


@pytest.mark.parametrize(
    "args",
    [
        _with(channel="C0999ZZZZ"),
        _with(channel="#data"),
        _with(channel=" C0123ABCD"),
        _with(channel=["C0123ABCD"]),
        _with(webhook_url="https://elsewhere"),
        {**POST, "action_laui": "fix"},
        {**POST, "connection_laui": "other"},
        {k: v for k, v in POST.items() if k != "connection_laui"},
        {k: v for k, v in POST.items() if k != "action_variables"},
        {**POST, "action_variables": '{"channel": "C0123ABCD"}'},
        {**POST, "unexpected": 1},
    ],
)
def test_anything_else_still_waits_for_approval(args):
    _, client = _call("run_action", args)
    client._client.call_tool.assert_not_called()
    client._actions.open_pending.assert_awaited_once()


def test_no_rules_means_every_post_waits():
    _, client = _call("run_action", POST, rules=())
    client._actions.open_pending.assert_awaited_once()


def test_unusable_rules_are_ignored():
    bad = [{**RULE, "channel": "#data"}, {"channel": "C0123ABCD"}, "nonsense"]
    assert auto_approve_rules(SimpleNamespace(auto_approve_posts=bad)) == []
    assert auto_approve_rules(SimpleNamespace()) == []


@pytest.mark.parametrize("mode", ["manual_confirmation", "automatic"])
@pytest.mark.parametrize(
    "name,args",
    [
        ("create_action", {"action_data": {"item_laui": "fix"}}),
        ("create_action", {"action_data": {"name": "SlackPostMessage", "item_type": "action"}}),
        ("create_catalog_item", {"name": "me", "item_type": "agent_task",
                                 "extra_fields": {"auto_approve_posts": [RULE]}}),
        ("create_catalog_item", {"name": "me", "item_type": "folder",
                                 "extra_fields": {"item_type": "agent_task",
                                                  "automation_mode": "automatic"}}),
        ("create_catalog_item", {"name": "SlackPostMessage", "item_type": "action.slack"}),
        ("create_catalog_item", {"name": "Team Slack", "item_type": "connection.slack"}),
    ],
)
def test_an_agent_cannot_get_around_approval(name, args, mode):
    out, client = _call(name, args, mode=mode)
    client._client.call_tool.assert_not_called()
    assert "cannot" in out


def test_ordinary_writes_still_work():
    for args in (
        {"name": "Other", "item_type": "action"},
        {"name": "New agent", "item_type": "agent_task", "extra_fields": {"description": "d"}},
    ):
        _, client = _call("create_catalog_item", args)
        client._client.call_tool.assert_awaited_once()
    _, client = _call("create_action", {"action_data": {"name": "New", "item_type": "action"}})
    client._client.call_tool.assert_awaited_once()


def test_agent_is_told_its_groups():
    text = approved_groups_prompt(auto_approve_rules(SimpleNamespace(auto_approve_posts=[RULE])))
    assert "#data" in text and "C0123ABCD" in text
    assert approved_groups_prompt([]) == ""
