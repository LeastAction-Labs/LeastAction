# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Runs an action in the API process and returns its result.

`POST /api/v1/action` sends the action to a Celery worker and only reports whether it
worked. A page that needs the data an action returns uses this service instead. Only
actions marked `sync` can run here: they share the API process, so they must be quick
and must only use packages that are installed in the backend image.
"""

import asyncio
import contextvars
import inspect
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bson import ObjectId
from fastapi import Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.session_context import get_session_id
from src.common.context_vars.user_context import get_current_token, get_user_laui
from src.common.exceptions import ActionTimeoutError, LAException, UnprocessableEntityError
from src.core.api.utils import convert_objectid_to_str
from src.core.catalog.service import CatalogService
from src.core.celery.utils import create_module_from_codeblock, load_module
from src.core.ee.keto.access_reader import AccessReader
from src.core.task.action.output_formats import check_output

SYNC_ACTION_TIMEOUT_SECONDS = 20
MAX_CONCURRENT_SYNC_ACTIONS = 8


class SyncActionRequest(BaseModel):
    item_laui: PydanticObjectId
    connection_laui: PydanticObjectId | None = None
    task_laui: PydanticObjectId | None = None
    action_variables: dict[str, Any] = Field(default_factory=dict)


class SyncActionService:
    def __init__(
        self,
        catalog_service: CatalogService,
        access_reader: AccessReader,
        timeout: float = SYNC_ACTION_TIMEOUT_SECONDS,
        action_dir: Path | None = None,
    ) -> None:
        self.catalog_service = catalog_service
        self.access_reader = access_reader
        self.timeout = timeout
        self.action_dir = action_dir or Path(tempfile.gettempdir()) / "leastaction_sync_actions"
        # Its own pool: a slow action must not use up the threads the rest of the API needs.
        self.executor = ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT_SYNC_ACTIONS, thread_name_prefix="sync-action"
        )

    async def run(self, request: SyncActionRequest) -> Any:
        action = await self._get_item(request.item_laui, "action")
        if not getattr(action, "sync", False):
            raise UnprocessableEntityError(
                message="This action cannot run directly",
                detail=(
                    f"Action '{action.name}' is not marked 'sync'. "
                    "Use POST /api/v1/action to run it on a worker."
                ),
            )
        codeblock = getattr(action, "codeblock", None)
        if not codeblock:
            raise UnprocessableEntityError(
                message="Action has no code", detail=f"Action '{action.name}' has no codeblock."
            )

        connection = {}
        if request.connection_laui:
            connection = (await self._get_item(request.connection_laui, "connection")).content or {}
        task = {}
        if request.task_laui:
            task_item = await self._get_item(request.task_laui, "task")
            task = convert_objectid_to_str(task_item.model_dump(mode="python"))
            task["laui"] = str(request.task_laui)

        session_id = get_session_id()
        action_object = {
            "laui": str(request.item_laui),
            "name": action.name,
            "session_id": session_id,
            # The person looking at the page, not the action's last editor.
            "user_laui": str(get_user_laui()),
            "user_access_token": get_current_token(),
            "connection_laui": str(request.connection_laui) if request.connection_laui else None,
            "connection": connection,
            "action_variables": request.action_variables,
            "action_type": "sync",
            "task": task,
        }

        context = contextvars.copy_context()
        future = asyncio.get_running_loop().run_in_executor(
            self.executor,
            context.run,
            self._execute,
            codeblock,
            session_id,
            action_object,
            request.action_variables,
        )
        try:
            result = await asyncio.wait_for(future, timeout=self.timeout)
        except TimeoutError as e:
            raise ActionTimeoutError(
                message="The action took too long",
                detail=f"Action '{action.name}' did not finish within {self.timeout:g} seconds.",
            ) from e
        except LAException:
            raise
        except Exception as e:
            raise UnprocessableEntityError(
                message=str(e) or "Action failed",
                detail=f"{type(e).__name__} in action '{action.name}'",
            ) from e
        output_format = getattr(action, "output_format", None)
        if output_format:
            return check_output(output_format, result, action.name)
        return jsonable_encoder(result)

    async def _get_item(self, item_laui: PydanticObjectId, expected_type: str) -> Any:
        await self.access_reader.check_item_view_access(str(item_laui), get_user_laui())
        item = await self.catalog_service.find_item(
            item_laui=ObjectId(item_laui), include_deleted=False
        )
        if item.item_type.split(".")[0] != expected_type:
            raise UnprocessableEntityError(
                message="Item type mismatch",
                detail=f"Item '{item_laui}' is a '{item.item_type}', expected '{expected_type}'.",
            )
        return item

    def _execute(
        self,
        codeblock: dict[str, str],
        session_id: str | None,
        action_object: dict[str, Any],
        action_variables: dict[str, Any],
    ) -> Any:
        files: list[Path] = []
        module = None
        try:
            files = create_module_from_codeblock(codeblock, self.action_dir, session_id)
            module = load_module(files[0])
            run = getattr(module, "run", None)
            if not callable(run) or inspect.iscoroutinefunction(run):
                raise UnprocessableEntityError(
                    message="Action cannot run", detail="The action needs a synchronous run()."
                )
            return run(action_object, **action_variables)
        finally:
            if module is not None:
                sys.modules.pop(module.__name__, None)
            for file in files:
                file.unlink(missing_ok=True)


def get_sync_action_service(request: Request) -> SyncActionService:
    return request.app.state.sync_action_service
