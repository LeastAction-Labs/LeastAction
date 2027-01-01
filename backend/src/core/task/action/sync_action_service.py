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
import hashlib
import inspect
import json
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bson import ObjectId
from fastapi import Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.session_context import (
    get_session_id,
    set_action_context,
    set_logger_context,
)
from src.common.context_vars.user_context import get_current_token, get_user_laui
from src.common.exceptions import ActionTimeoutError, LAException, UnprocessableEntityError
from src.common.logger.logger import log_error, log_info
from src.core.api.utils import convert_objectid_to_str
from src.core.catalog.service import CatalogService
from src.core.celery.utils import create_module_from_codeblock, load_module
from src.core.ee.keto.access_reader import AccessReader
from src.core.task.action.job_copies import JobCopies, JobsView
from src.core.task.action.output_formats import check_output

SYNC_ACTION_TIMEOUT_SECONDS = 20
MAX_CONCURRENT_SYNC_ACTIONS = 8
JOBS_PER_REQUEST = 1000


class SyncActionRequest(BaseModel):
    item_laui: PydanticObjectId
    connection_laui: PydanticObjectId | None = None
    task_laui: PydanticObjectId | None = None
    action_variables: dict[str, Any] = Field(default_factory=dict)
    # Which jobs to return. Only for actions with the output format run_details.
    view: JobsView | None = None


class SyncActionService:
    def __init__(
        self,
        catalog_service: CatalogService,
        access_reader: AccessReader,
        timeout: float = SYNC_ACTION_TIMEOUT_SECONDS,
        action_dir: Path | None = None,
        job_copies: JobCopies | None = None,
    ) -> None:
        self.catalog_service = catalog_service
        self.access_reader = access_reader
        self.timeout = timeout
        self.action_dir = action_dir or Path(tempfile.gettempdir()) / "leastaction_sync_actions"
        # Its own pool: a slow action must not use up the threads the rest of the API needs.
        self.executor = ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT_SYNC_ACTIONS, thread_name_prefix="sync-action"
        )
        # Actions with an output format only ask their service. LeastAction's own actions call
        # them through this API, so sharing one pool could make both wait for each other.
        self.service_executor = ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT_SYNC_ACTIONS, thread_name_prefix="sync-service"
        )
        self.job_copies = job_copies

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

        output_format = getattr(action, "output_format", None)
        if output_format == "run_details":
            return await self._run_details(request, action.name, codeblock, action_object)
        result = await self._execute_action(
            action.name, codeblock, action_object, request.action_variables, bool(output_format)
        )
        if output_format:
            return check_output(output_format, result, action.name)
        return jsonable_encoder(result)

    async def _run_details(
        self,
        request: SyncActionRequest,
        name: str,
        codeblock: dict[str, str],
        action_object: dict[str, Any],
    ) -> dict[str, Any]:
        """The jobs of one run, from LeastAction's copy. Access was checked before this."""
        if self.job_copies is None:
            raise UnprocessableEntityError(message="This installation keeps no copies of runs")
        variables = {
            key: value
            for key, value in request.action_variables.items()
            if key not in ("limit", "page_token")
        }
        if not variables.get("run_id"):
            raise UnprocessableEntityError(message=f"Action '{name}' needs the variable run_id")

        async def read_page(token: str | None) -> dict[str, Any]:
            page = {**variables, "limit": JOBS_PER_REQUEST, "page_token": token}
            result = await self._execute_action(name, codeblock, action_object, page, True)
            return check_output("run_details", result, name)

        # With a connection, everybody who may use it gets the same answer. Without one, the
        # answer can depend on what the person may view, so it is not shared.
        source = action_object["connection_laui"] or f"user/{action_object['user_laui']}"
        identity = [action_object["laui"], codeblock, source, variables]
        key = hashlib.sha256(json.dumps(identity, sort_keys=True, default=str).encode()).hexdigest()
        return await self.job_copies.read(key, read_page, request.view or JobsView())

    async def _execute_action(
        self,
        name: str,
        codeblock: dict[str, str],
        action_object: dict[str, Any],
        action_variables: dict[str, Any],
        asks_service: bool,
    ) -> Any:
        context = contextvars.copy_context()
        future = asyncio.get_running_loop().run_in_executor(
            self.service_executor if asks_service else self.executor,
            context.run,
            self._execute,
            codeblock,
            action_object["session_id"],
            action_object,
            action_variables,
        )
        try:
            return await asyncio.wait_for(future, timeout=self.timeout)
        except TimeoutError as e:
            raise ActionTimeoutError(
                message="The action took too long",
                detail=f"Action '{name}' did not finish within {self.timeout:g} seconds.",
            ) from e
        except LAException:
            raise
        except Exception as e:
            raise UnprocessableEntityError(
                message=str(e) or "Action failed",
                detail=f"{type(e).__name__} in action '{name}'",
            ) from e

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
        # Runs in a copy of the request's context, so this does not reach other requests. The log
        # viewer finds an action's log by session id, in the folder that a worker uses as well.
        task_laui = action_object["task"].get("laui") or "no-task-laui"
        set_logger_context({"task_laui": task_laui})
        set_action_context({"name": action_object["name"], "action_type": None})
        files: list[Path] = []
        module = None
        started = time.monotonic()
        log_info("action", "SyncActionService", "started", "Running in the API, without a worker")
        try:
            files = create_module_from_codeblock(codeblock, self.action_dir, session_id)
            module = load_module(files[0])
            run = getattr(module, "run", None)
            if not callable(run) or inspect.iscoroutinefunction(run):
                raise UnprocessableEntityError(
                    message="Action cannot run", detail="The action needs a synchronous run()."
                )
            result = run(action_object, **action_variables)
            seconds = time.monotonic() - started
            log_info("action", "SyncActionService", "finished", f"Finished in {seconds:.1f} s")
            return result
        except Exception as e:
            log_error("action", "SyncActionService", "failed", f"{e}\n{traceback.format_exc()}")
            raise
        finally:
            if module is not None:
                sys.modules.pop(module.__name__, None)
            for file in files:
                file.unlink(missing_ok=True)


def get_sync_action_service(request: Request) -> SyncActionService:
    return request.app.state.sync_action_service
