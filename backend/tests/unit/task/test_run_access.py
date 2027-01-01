# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from types import SimpleNamespace

import pytest
from bson import ObjectId
from fastapi import HTTPException

from src.common.exceptions import AuthorizationError
from src.core.api import dependencies
from src.core.api.dependencies import validate_access_for_create_run


class Access:
    """The person may use every item except the ones named here."""

    def __init__(self, *denied):
        self.denied = denied

    async def check_item_view_access(self, item_laui, user_laui):
        if item_laui in self.denied:
            raise AuthorizationError(message="Access denied")

    check_item_edit_access = check_item_view_access

    async def batch_check_permissions_aliter(self, item_lauis_with_permissions, user_laui):
        return [laui not in self.denied for laui, _ in item_lauis_with_permissions]


async def validate(path, access, **request):
    api_request = SimpleNamespace(url=SimpleNamespace(path=path))
    return await validate_access_for_create_run(api_request, SimpleNamespace(**request), access)


@pytest.fixture(autouse=True)
def person(monkeypatch):
    monkeypatch.setattr(dependencies, "get_user_laui", lambda: "person")


@pytest.mark.asyncio
async def test_running_an_action_needs_access_to_its_connection():
    run = {"item_laui": "action", "connection_laui": "secret"}
    with pytest.raises(AuthorizationError):
        await validate("/api/v1/action", Access("secret"), **run)
    assert await validate("/api/v1/action", Access(), **run)


@pytest.mark.asyncio
@pytest.mark.parametrize("connection", [None, ""])
async def test_an_action_without_a_connection_runs(connection):
    run = {"item_laui": "action", "connection_laui": connection}
    assert await validate("/api/v1/action", Access("secret"), **run)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", ["pre_actions", "create_actions", "running_actions", "post_actions"]
)
async def test_a_task_needs_access_to_the_connections_of_its_actions(kind):
    action = {"laui": str(ObjectId()), "connection_laui": "secret", "action_variables": {}}
    task = {"parent_laui": "flow", "actions": {kind: [action]}}
    with pytest.raises(HTTPException) as error:
        await validate("/api/v1/task", Access("secret"), **task)
    assert error.value.status_code == 403
    assert await validate("/api/v1/task", Access(), **task)
