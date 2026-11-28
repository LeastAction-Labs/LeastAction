# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The provenance stamp: a doc_wiki created during an agent run is filed against
that run's conversation, and nothing else is. Without it a chat's side rail lists
nothing the chat produced.

Includes the wiring test, not just the rule: the helper is only worth anything if
the agent's actual creation path calls it, and that is the part a refactor drops.
"""

from unittest.mock import AsyncMock, patch

import pytest

from src.common.context_vars.thread_context import (
    stamp_thread_provenance,
    thread_context,
)


def _doc(**kw):
    return {"item_type": "doc_wiki", "name": "Weekly summary", **kw}


def test_stamps_a_doc_wiki_created_during_a_run():
    with thread_context("thread-abc"):
        assert stamp_thread_provenance(_doc())["created_by_thread_laui"] == "thread-abc"


def test_stamps_a_subtype_too():
    """Schemas are matched on the base type, as everywhere else in the catalog."""
    with thread_context("thread-abc"):
        out = stamp_thread_provenance(_doc(item_type="doc_wiki.note"))
    assert out["created_by_thread_laui"] == "thread-abc"


def test_leaves_an_explicit_value_alone():
    """A caller that sets it itself is not second-guessed."""
    with thread_context("thread-other"):
        out = stamp_thread_provenance(_doc(created_by_thread_laui="thread-original"))
    assert out["created_by_thread_laui"] == "thread-original"


def test_no_thread_no_stamp():
    """A user creating a document by hand is in no conversation, and the row
    should say so rather than being attributed to whatever ran last."""
    with thread_context(None):
        assert "created_by_thread_laui" not in stamp_thread_provenance(_doc())


def test_leaves_other_item_types_alone():
    """doc_wiki is the only schema that declares the field — inventing it
    elsewhere would be rejected on validation."""
    with thread_context("thread-abc"):
        out = stamp_thread_provenance({"item_type": "skill", "name": "Weekly digest"})
    assert "created_by_thread_laui" not in out


@pytest.mark.asyncio
async def test_worker_create_item_stamps_and_creates():
    """The wiring: the AM worker's own creates (agent actions, memory) go out tagged,
    and to /catalog/create. #66 pointed this at /catalog/search, so every worker
    create silently created nothing, approval queue included."""
    from src.core.celery.client import APIClient

    sent = {}

    class _Resp:
        @staticmethod
        def raise_for_status():
            return None

        @staticmethod
        def json():
            return {"item_laui": "new"}

    async def _fake_request(method, path, json=None, **kw):
        sent.update(method=method, path=path, body=json or {})
        return _Resp()

    client = APIClient.__new__(APIClient)
    client._build_headers = lambda token: {}
    with patch.object(client, "_request", AsyncMock(side_effect=_fake_request)):
        with thread_context("thread-abc"):
            assert await client.create_item("tok", _doc()) == {"item_laui": "new"}
    assert (sent["method"], sent["path"]) == ("post", "/catalog/create")
    assert sent["body"]["created_by_thread_laui"] == "thread-abc"


@pytest.mark.asyncio
async def test_mcp_create_catalog_item_stamps_what_it_sends():
    """The other half of the wiring: whatever the MODEL creates through the
    generic MCP tool is tagged too. The real
    registered tool is invoked, so deleting the stamp from it fails this."""
    from unittest.mock import MagicMock

    from src.core.mcp import server as mcp_server

    sent = {}

    async def _fake_api(method, path, json=None, **kw):
        sent.update(json or {})
        return {"item_laui": "new"}

    with patch.object(mcp_server, "mcp_api", _fake_api):
        mcp = mcp_server.create_mcp_server(MagicMock())
        tool = await mcp.get_tool("create_catalog_item")
        with thread_context("thread-abc"):
            await tool.run({"name": "Weekly summary", "item_type": "doc_wiki", "parent_laui": "p"})
    assert sent["created_by_thread_laui"] == "thread-abc"
