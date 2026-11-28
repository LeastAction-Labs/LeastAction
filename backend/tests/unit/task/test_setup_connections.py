# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""A setup re-run fills an existing connection's empty fields and keeps the rest:
an empty CLAUDE_API_KEY in .env used to blank a key pasted in the UI."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from bson import ObjectId

import setup

TEMPLATE = {
    "item_type": "connection.anthropic",
    "name": "ClaudeApi",
    "parent_laui": str(ObjectId()),
    "content": {"api_key": "", "model": "claude-haiku-4-5-20251001", "token_limit": 10000},
}


def _run(existing_laui, stored=None, fails=False):
    response = MagicMock()
    response.json.return_value = {"content": stored or {}}
    response.raise_for_status.side_effect = (
        setup.requests.RequestException("down") if fails else None
    )
    with (
        patch.object(setup, "find_item", AsyncMock(return_value=existing_laui)),
        patch.object(setup.requests, "get", return_value=response),
    ):
        return asyncio.run(setup._keep_existing_connection_values(None, dict(TEMPLATE)))


def test_new_connection_takes_the_template():
    assert _run(None) == TEMPLATE


def test_existing_values_are_kept_and_empty_ones_filled():
    stored = {"api_key": "sk-pasted", "model": "claude-sonnet-4-6", "thinking": {"type": "enabled"}}
    content = _run(str(ObjectId()), stored)["content"]
    assert content["api_key"] == "sk-pasted"  # not blanked by the empty env
    assert content["model"] == "claude-sonnet-4-6"  # the user's change survives
    assert content["thinking"] == {"type": "enabled"}  # fields the template lacks survive
    assert content["token_limit"] == 10000  # a missing field is filled


def test_unreadable_connection_is_left_alone():
    body = _run(str(ObjectId()), fails=True)
    assert "content" not in body and body["name"] == "ClaudeApi"
