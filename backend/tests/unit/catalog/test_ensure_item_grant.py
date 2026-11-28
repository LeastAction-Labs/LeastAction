# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""ensure_item_exists waits for a new folder's owner grant before returning, so the
caller's next write under it is not refused while Keto catches up."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from bson import ObjectId

from src.common.exceptions import AuthorizationError
from src.core.catalog.orchestrator import ItemOrchestrator

NEW = str(ObjectId())


def _orchestrator(existing: list, grant_after: int):
    orch = ItemOrchestrator.__new__(ItemOrchestrator)
    orch.search = AsyncMock(return_value=SimpleNamespace(items=existing))
    orch.create_item = AsyncMock(return_value=SimpleNamespace(item_laui=NEW))
    checks = {"n": 0}

    async def check(item_laui, user_laui):
        checks["n"] += 1
        if checks["n"] <= grant_after:
            raise AuthorizationError(message="Access denied", detail="not yet")

    orch.catalog_service = SimpleNamespace(
        access_reader=SimpleNamespace(check_item_edit_access=check)
    )
    return orch, checks


def _run(orch):
    request = MagicMock()
    request.model_dump.return_value = {"name": "Requests", "item_type": "folder.ai"}
    with (
        patch("src.core.catalog.orchestrator.get_user_laui", return_value="user"),
        patch("src.core.catalog.orchestrator.asyncio.sleep", new=AsyncMock()) as sleep,
    ):
        laui = asyncio.run(orch.ensure_item_exists(request))
    return laui, sleep


def test_waits_until_the_new_folder_is_editable():
    orch, checks = _orchestrator(existing=[], grant_after=2)
    laui, sleep = _run(orch)
    assert str(laui) == NEW
    assert checks["n"] == 3
    assert sleep.await_count == 2


def test_gives_up_after_the_bounded_wait():
    orch, checks = _orchestrator(existing=[], grant_after=99)
    laui, sleep = _run(orch)
    assert str(laui) == NEW
    assert checks["n"] == len(ItemOrchestrator._GRANT_WAITS)


def test_existing_folder_does_not_wait():
    orch, checks = _orchestrator(existing=[SimpleNamespace(laui=NEW)], grant_after=0)
    _run(orch)
    assert checks["n"] == 0
    orch.create_item.assert_not_called()
