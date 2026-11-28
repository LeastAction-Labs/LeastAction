# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The legacy chat loop must narrow the model's tool set to the agent_task's
``tool_allowlist`` — it did not, so an allowlist was enforced only on the
deep-engine path and a legacy agent that asked for four tools was handed every
tool the MCP server exposes."""

from types import SimpleNamespace

import pytest

from src.core.am.celery.engine import prompting
from src.core.am.celery.engine.prompting import attachment_context, output_parent
from src.core.am.celery.operators.chat_loop import _allowed_tools

TOOLS = [
    {"name": "read_document"},
    {"name": "create_catalog_item"},
    {"name": "delete_item"},
    {"name": "aws_redshift"},
]


def test_allowlist_hides_everything_not_granted():
    item = SimpleNamespace(tool_allowlist=[{"name": "read_document"}])
    assert [t["name"] for t in _allowed_tools(TOOLS, item)] == ["read_document"]


def test_allowlist_accepts_tool_grant_objects():
    item = SimpleNamespace(tool_allowlist=[SimpleNamespace(name="create_catalog_item")])
    assert [t["name"] for t in _allowed_tools(TOOLS, item)] == ["create_catalog_item"]


def test_no_allowlist_is_no_limit():
    """Every agent_task predating the field has none, and must keep its tools."""
    for item in (SimpleNamespace(tool_allowlist=None), SimpleNamespace(), None):
        assert _allowed_tools(TOOLS, item) == TOOLS


def test_granted_name_the_server_does_not_expose_is_simply_absent():
    item = SimpleNamespace(tool_allowlist=[{"name": "read_document"}, {"name": "nonexistent"}])
    assert [t["name"] for t in _allowed_tools(TOOLS, item)] == ["read_document"]


def test_output_parent_only_for_an_agent_that_can_create():
    """create_catalog_item needs a parent_laui and nothing else in a run carries
    one; an agent that cannot create is told nothing about where it would write."""
    can_create = SimpleNamespace(
        tool_allowlist=[{"name": "create_catalog_item"}], parent_laui="team123"
    )
    assert output_parent(can_create) == "team123"

    filler = SimpleNamespace(tool_allowlist=[{"name": "fill_field"}], parent_laui="team123")
    assert output_parent(filler) is None

    # No allowlist: an agent that asked for no limit gets no new instruction.
    assert output_parent(SimpleNamespace(tool_allowlist=None, parent_laui="team123")) is None


def _api(name: str, kind: str) -> SimpleNamespace:
    async def get_item(_token, _laui):
        return SimpleNamespace(name=name, kind=kind)

    return SimpleNamespace(get_item=get_item)


@pytest.mark.asyncio
async def test_create_parent_reaches_the_prompt():
    """The agent is given its output folder and nothing else — create_catalog_item
    fills project_laui/account_laui off that folder. Being asked for ids it has no
    tool to look up is what made it stop mid-run to ask the user for a project id."""
    ctx = SimpleNamespace(user_access_token="t")
    block = await attachment_context(ctx, _api("Orders spec", "template_source"), ["src1"], "team1")

    assert "parent_laui = team1" in block
    assert "project_laui" not in block and "account_laui" not in block
    assert "Orders spec" in block and "read it with get_catalog_item" in block


@pytest.mark.asyncio
async def test_no_create_ids_block_for_an_agent_that_cannot_create():
    ctx = SimpleNamespace(user_access_token="t")
    block = await attachment_context(ctx, _api("Orders spec", "template_source"), ["src1"], None)
    assert "project_laui" not in block and "Orders spec" in block
