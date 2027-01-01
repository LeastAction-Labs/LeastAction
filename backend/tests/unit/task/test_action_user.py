# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId

from src.core.catalog import orchestrator
from src.core.catalog.orchestrator import ItemOrchestrator


@pytest.mark.asyncio
async def test_an_action_runs_as_the_person_who_runs_it(monkeypatch):
    monkeypatch.setattr(orchestrator, "get_user_laui", lambda: "clicker")
    action = SimpleNamespace(
        item_type="action", name="Echo", updated_by=ObjectId(), created_by=ObjectId()
    )
    catalog = SimpleNamespace(find_item=AsyncMock(return_value=action))
    actions = SimpleNamespace(create_actions=AsyncMock(return_value=True))
    service = ItemOrchestrator(MagicMock(), catalog, actions, *[MagicMock()] * 3)
    request = SimpleNamespace(item_type="action", item_laui=str(ObjectId()), action_variables={})
    assert await service.create_run_action(request) == {"result": True}
    assert actions.create_actions.await_args.args[1] == "clicker"
