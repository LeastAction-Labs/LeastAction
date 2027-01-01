# this will be deleted

# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Catalog-backed medium-term memory (``agent_design.md`` §3.5).

Memory facts live as catalog ``memory`` items under the project's ``ai/memory``
folder — so a user can **see and delete** them like any other catalog item
(unlike the old Mongo-only ``MemoryStore``). Written end-of-turn, retrieved into
the system prompt at the start of the next turn. Acts as the calling user (worker
token), the same identity the rest of the run uses.
"""

import uuid

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error
from src.core.celery.client import APIClient

_MEMORY_FOLDER = "memory"


class MemoryProxy:
    def __init__(self, cfg: AMConfig, api_client: APIClient) -> None:
        self.cfg = cfg
        self.api_client = api_client

    async def _memory_folder(
        self, token: str, agent_task_laui: str, parent_hint=None, create: bool = True
    ) -> str | None:
        """The agent's ``<agent folder>/memory`` folder (co-located with the agent).
        ``parent_hint`` (the agent's folder, already known by the caller) avoids a
        re-fetch of the agent. ``create=False`` for reads (don't make empty folders)."""
        parent = parent_hint
        if not parent:
            agent = await self.api_client.get_item(token, str(agent_task_laui))
            parent = agent.parent_laui
        if not parent:
            return None
        if create:
            return await self.api_client.ensure_subfolder(token, str(parent), _MEMORY_FOLDER)
        return await self.api_client.find_child_folder(token, str(parent), _MEMORY_FOLDER)

    async def write(
        self,
        token: str,
        agent_task_laui: str,
        content: str,
        agent_parent_laui=None,
        sector: str = "semantic",
        thread_laui: str | None = None,
        source_session_id: str | None = None,
    ) -> str | None:
        """Create a ``memory`` item under ``<agent folder>/memory`` (idempotent on
        identical content for the same agent)."""
        content = (content or "").strip()
        if not content:
            return None
        folder = await self._memory_folder(token, agent_task_laui, parent_hint=agent_parent_laui)
        if not folder:
            log_error(
                "am", "am.celery.memory", "write", f"no memory folder for agent {agent_task_laui}"
            )
            return None
        # inherit clean string project/account from the folder — robust against
        # the caller's ids being raw ObjectIds (not JSON-serialisable) or missing.
        finfo = await self.api_client.get_item(token, folder) or {}
        proj = finfo.project_laui
        acct = finfo.account_laui
        for e in await self.api_client.get_children(token, folder, "memory"):
            if (e.get("content") or "").strip() == content and str(e.get("agent_task_laui")) == str(
                agent_task_laui
            ):
                return str(e.get("laui") or "")
        res = await self.api_client.create_item(
            token,
            {
                "item_type": "memory",
                "name": (content[:60].strip() or "memory") + " · " + uuid.uuid4().hex[:4],
                "parent_laui": str(folder),
                "project_laui": proj,
                "account_laui": acct,
                "content": content,
                "agent_task_laui": str(agent_task_laui),
                "sector": sector,
                "thread_laui": str(thread_laui) if thread_laui else None,
                "source_session_id": str(source_session_id) if source_session_id else None,
                "salience": 1.0,
            },
        )
        return (res or {}).get("item_laui")

    async def retrieve(
        self, token: str, agent_task_laui: str, agent_parent_laui=None, limit: int = 8
    ) -> list[dict]:
        """The agent's ``limit`` most-recent memory items, newest first.

        Uses ``get_children`` (the existing child-listing API) with a server-side
        ``created_at`` desc sort — one call, no fetch-all-and-sort, read-only (no
        folder created). The folder can be shared by sibling agents, so we still
        scope by ``agent_task_laui``; fetch a few extra to cover that filter."""
        folder = await self._memory_folder(
            token, agent_task_laui, parent_hint=agent_parent_laui, create=False
        )
        if not folder:
            return []
        items = await self.api_client.get_children(
            token,
            folder,
            "memory",
            limit=max(limit * 5, 50),
            sort_by="created_at",
            sort_order="desc",
        )
        mine = [
            it
            for it in items
            if str(it.get("agent_task_laui")) == str(agent_task_laui) and (it.get("content") or "")
        ]
        return mine[:limit]
