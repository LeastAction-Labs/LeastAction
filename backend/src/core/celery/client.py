# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import asyncio
from datetime import UTC, datetime
import json
import traceback
from typing import Any, Optional

import httpx
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.thread_context import stamp_thread_provenance
from src.common.logger.logger import log_error, log_info
from src.core.am.api_request import UpdateThreadRequest
from src.core.am.skill_refinement.api_request import RefineSkillRequest
from src.core.am.thread.api_request import TurnRequest
from src.core.am.thread.service import Thread
from src.core.am.wiki.api_request import WikiIngestDocumentsRequest, WikiUpdateRequest
from src.core.api.utils import convert_objectid_to_str
from src.core.catalog.api_request import CreateItemResponse
from src.core.catalog.item.schema import Item
from src.core.task.schema import TaskUpdateData

_RETRYABLE_ERRORS = (
    httpx.RemoteProtocolError,
    httpx.LocalProtocolError,
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.ReadTimeout,
    httpx.WriteError,
)
_MAX_RETRIES = 3
_BACKOFF_DELAYS = (1, 2, 4, 7, 11)


class APIClient:
    def __init__(self, base_url: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(90.0),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        return await getattr(self._client, method)(url, **kwargs)

    async def _request_with_retry(self, method: str, url: str, **kwargs) -> httpx.Response:
        last_exc: Exception | None = None
        last_response: httpx.Response | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = await getattr(self._client, method)(url, **kwargs)
                if response.status_code == 503 and attempt < _MAX_RETRIES - 1:
                    try:
                        is_write_conflict = response.json().get("detail") == "write_conflict"
                    except Exception:
                        is_write_conflict = False
                    if is_write_conflict:
                        wait = _BACKOFF_DELAYS[attempt]
                        log_info(
                            "api_client",
                            "APIClient",
                            "_request_with_retry",
                            f"{url} returned write_conflict — retry {attempt + 1}/{_MAX_RETRIES} in {wait}s",
                        )
                        last_response = response
                        await asyncio.sleep(wait)
                        continue
                return response
            except _RETRYABLE_ERRORS as exc:
                last_exc = exc
                if attempt < _MAX_RETRIES - 1:
                    wait = _BACKOFF_DELAYS[attempt]
                    log_info(
                        "api_client",
                        "APIClient",
                        "_request_with_retry",
                        f"{url} failed ({type(exc).__name__}) — retry {attempt + 1}/{_MAX_RETRIES} in {wait}s",
                    )
                    await asyncio.sleep(wait)
        if last_exc:
            raise last_exc
        log_error(
            "api_client",
            "APIClient",
            "_request_with_retry",
            f"{url} write_conflict retries exhausted after {_MAX_RETRIES} attempts. Last response: {last_response.status_code} {last_response.text}",
        )
        return last_response

    def _build_headers(
        self,
        auth_token: str,
        additional_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        """Build headers with authentication token

        Args:
            auth_token: Required authentication token for the request
            additional_headers: Optional additional headers to include
        """
        headers = {}
        headers["Cookie"] = f"frontend_token={auth_token}"
        if additional_headers:
            headers.update(additional_headers)
        return headers

    async def update_item(
        self, auth_token: str, system_auth_token: str, task_laui: str, update_data: TaskUpdateData
    ) -> str:
        update_json_str = update_data.model_dump_json(exclude_none=True)
        update_dict = json.loads(update_json_str)
        response = await self._request_with_retry(
            "post",
            f"/task/update/{task_laui}",
            json=update_dict,
            headers=self._build_headers(auth_token, {"X-System-Auth-Token": system_auth_token}),
        )
        if response.status_code != 200:
            log_error(
                "celery",
                "APIClient",
                "update_item",
                f"Update failed with {response.status_code}: {response.text}",
            )
        response.raise_for_status()
        return str(task_laui)

    async def get_item(
        self, auth_token: str, item_laui: str, session_id: str | None = None
    ) -> Item:
        response = await self._request(
            "get",
            "/catalog/get",
            params={"item_laui": item_laui},
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        return Item(**data)

    async def finish_task(
        self, auth_token: str, system_auth_token: str, task_laui: str, session_id: str | None = None
    ):
        additional_headers = {"X-System-Auth-Token": system_auth_token}
        response = await self._request_with_retry(
            "post",
            f"/task/finish/{task_laui}",
            headers=self._build_headers(auth_token, additional_headers),
        )
        response.raise_for_status()

    async def get_tasks_ready_to_run(
        self, auth_token: str, project_laui: PydanticObjectId
    ) -> list[dict]:
        additional_headers = {"X-System-Auth-Token": auth_token}
        response = await self._request(
            "get",
            f"/catalog/get/tasks_ready_to_run/{project_laui}",
            headers=self._build_headers(auth_token, additional_headers),
        )
        response.raise_for_status()
        return response.json()

    async def run_multiple_tasks(self, auth_token: str, tasks: dict[str, Any]) -> dict[str, Any]:
        payload = {"task_lauis": tasks["task_lauis"]}
        response = await self._request(
            "post", "/task/multiple_tasks", json=payload, headers=self._build_headers(auth_token)
        )
        if response.status_code != 200:
            log_error(
                "celery",
                "APIClient",
                "run_multiple_tasks",
                f"Task execution failed with status {response.status_code}: {response.text}",
            )
        response.raise_for_status()
        return response.json()

    async def get_project(self, auth_token: str, item_laui: PydanticObjectId) -> dict[str, Any]:
        response = await self._request(
            "get",
            "/catalog/get",
            params={"item_laui": str(item_laui)},
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        return response.json()

    async def update_project_metadata(
        self,
        auth_token: str,
        item_laui: str,
        item_type: str,
        name: str,
        parent_laui: str | None,
        folder_metadata: dict,
        account_laui: str | None = None,
        project_laui: str | None = None,
    ) -> str:
        payload = {
            "item_laui": item_laui,
            "item_type": item_type,
            "name": name,
            "folder_metadata": folder_metadata,
        }
        if parent_laui:
            payload["parent_laui"] = parent_laui
        if account_laui:
            payload["account_laui"] = account_laui
        if project_laui:
            payload["project_laui"] = project_laui

        response = await self._request_with_retry(
            "post", "/catalog/create", json=payload, headers=self._build_headers(auth_token)
        )
        if response.status_code != 200:
            log_error(
                "celery",
                "APIClient",
                "update_project_metadata",
                f"Update failed with status {response.status_code}: {response.text}",
            )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            log_error(
                "celery",
                "APIClient",
                "update_project_metadata",
                f"HTTPStatusError for item_laui={item_laui}: {e}\n{traceback.format_exc()}",
            )
            raise
        response_data = CreateItemResponse(**response.json())
        return response_data.item_laui

    async def get_running_tasks(
        self, auth_token: str, project_laui: PydanticObjectId
    ) -> list[dict]:
        response = await self._request(
            "get",
            "/catalog/get",
            params={
                "item_laui": str(project_laui),
                "item_type": "task",
                "filter_state": "running",
                "parent_or_child": "child",
                "per_page": 100,
            },
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and "items" in data:
            return [item.get("item", item) for item in data["items"]]
        if isinstance(data, list):
            return data
        return []

    async def append_turn(self, body: TurnRequest, auth_token: str) -> int:
        response = await self._request(
            "post",
            "/am/thread/turn",
            json=convert_objectid_to_str(body.model_dump()),
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        return data

    async def update_thread(self, body: UpdateThreadRequest, auth_token: str):
        response = await self._request(
            "post",
            "/am/thread/update",
            # mode="json": last_heartbeat is a datetime, which plain model_dump()
            # leaves as an object the HTTP client cannot serialise
            json=convert_objectid_to_str(body.model_dump(mode="json")),
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        return data

    async def wiki_update(self, body: WikiUpdateRequest, auth_token: str):
        response = await self._request(
            "post",
            "/am/wiki/update",
            json=convert_objectid_to_str(body.model_dump()),
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        return data

    async def get_thread(self, thread_laui: PydanticObjectId, auth_token: str) -> Thread:
        response = await self._request(
            "get",
            f"/am/thread/{thread_laui}",
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        return Thread(**data)

    async def ingest_documents(self, body: WikiIngestDocumentsRequest, auth_token: str):
        response = await self._request(
            "post",
            "/am/wiki/ingest",
            json=convert_objectid_to_str(body.model_dump()),
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        data = response.json()
        return data

    async def list_children(
        self,
        token: str,
        parent_laui: str,
        item_type: str,
        limit: int = 100,
    ) -> list[dict]:
        """POST /catalog/search filtered by parent_laui + item_type; returns items.
        A ``projection.include`` is required — without it the endpoint returns
        ``name: None`` (and drops the other fields callers need for folder-name
        matching + refinement dedup)."""
        body = {
            "item_filter": {"parent_laui": parent_laui, "item_type": item_type},
            "projection": {
                "include": [
                    "laui",
                    "name",
                    "item_type",
                    "parent_laui",
                    "target_skill_laui",
                    "section_to",
                    "state",
                    "content",
                    "agent_task_laui",
                    "sector",
                    "project_laui",
                    "account_laui",
                    "created_at",
                ]
            },
            "pagination": {"per_page": limit, "page": 1},
        }
        response = await self._request(
            "post",
            "/catalog/search",
            json=convert_objectid_to_str(body),
            headers=self._build_headers(token),
        )
        response.raise_for_status()
        data = response.json()
        items = data.get("items", []) or []
        return [it.get("item", it) if isinstance(it, dict) else it for it in items]

    async def find_child_folder(
        self, token: str, parent_laui: str, name: str, item_type: str = "folder.ai"
    ) -> str | None:
        """Laui of the ``item_type`` folder child named ``name`` under ``parent_laui`` (or None)."""
        for ch in await self.list_children(token, parent_laui, item_type):
            if (ch.get("name") or "") == name:
                return str(ch.get("laui"))
        return None

    async def ensure_subfolder(
        self, token: str, parent_laui, name: str, item_type: str = "folder.ai"
    ) -> str | None:
        """Find (or create) a folder of ``item_type`` (default ``folder.ai``) named ``name``
        **directly under ``parent_laui``**, inheriting the parent's project/account. Used to
        co-locate AM-managed items next to what they relate to — ``<skill folder>/skill_refinement``,
        ``<agent folder>/memory``, ``<team>/Connections`` — so they're easy to find and debug.

        Inheriting project/account from the parent means it never fails on a caller
        passing a null/ObjectId account."""
        if not parent_laui:
            return None
        parent_laui = str(parent_laui)
        existing = await self.find_child_folder(token, parent_laui, name, item_type)
        if existing:
            return existing
        pinfo = await self.get_item(token, parent_laui) or {}
        # a folder.project IS the project, so its own project_laui is null — use its
        # laui as the project for children (otherwise inherit the parent's project).
        proj = pinfo.project_laui or (
            parent_laui if str(pinfo.item_type or "").startswith("folder.project") else None
        )
        res = await self.create_item(
            token,
            {
                "item_type": item_type,
                "name": name,
                "parent_laui": parent_laui,
                "project_laui": proj,
                "account_laui": pinfo.account_laui,
            },
        )
        return (res or {}).get("item_laui")

    async def create_item(self, token: str, payload: dict) -> dict | None:
        """POST /catalog/create (flat payload incl. item_type, name, parent_laui, …)."""
        # Which conversation produced this row. Stamped here rather than in core's
        # orchestrator: this client is only ever called from an agent run, whereas
        # the orchestrator also serves items a user creates by hand.
        stamp_thread_provenance(payload)
        response = await self._request(
            "post",
            "/catalog/create",
            json=convert_objectid_to_str(payload),
            headers=self._build_headers(token),
        )
        response.raise_for_status()
        return response.json()

    async def get_children(
        self,
        token: str,
        parent_laui: str,
        item_type: str | None = None,
        limit: int = 100,
        sort_by: str | None = None,
        sort_order: str = "desc",
    ) -> list[dict]:
        """GET /catalog/get?parent_or_child=child — the standard child listing the UI
        uses. Returns child items (full, per the type's ``projection_fields``). Pass
        ``sort_by`` (e.g. ``created_at``) to get them already ordered, so the caller
        doesn't fetch-all-and-sort."""
        params: dict = {
            "item_laui": str(parent_laui),
            "parent_or_child": "child",
            "per_page": limit,
            "page": 1,
            "item_permission": "view",
        }
        if item_type:
            params["item_type"] = item_type
        if sort_by:
            params["sort_by"] = sort_by
            params["sort_order"] = sort_order
        response = await self._request(
            "get",
            "/catalog/get",
            params=convert_objectid_to_str(params),
            headers=self._build_headers(token),
        )
        response.raise_for_status()
        data = response.json()
        items = data.get("items", []) or []
        return [it.get("item", it) if isinstance(it, dict) else it for it in items]

    async def refine_skill(self, body: RefineSkillRequest, auth_token: str):
        response = await self._request(
            "post",
            "/am/skill/refine",
            json=convert_objectid_to_str(body),
            headers=self._build_headers(auth_token),
        )
        response.raise_for_status()
        return response.json()

    async def search_items(
        self,
        token: str,
        item_type: str,
        per_page: int = 5,
        projection: list[str] | None = None,
        filters: dict | None = None,
    ) -> list[dict]:
        """POST /catalog/search → items of ``item_type`` (base-type match, e.g. ``operator``
        returns all ``operator.*``). ``projection`` selects the fields to include.

        ``filters`` adds equality clauses on any other column (the search endpoint's
        item_filter accepts extra fields and passes them straight through to the query).
        It exists so a caller after ONE flavour of a shared item type — the
        ``doc_wiki(kind=template_source)`` rows among every other doc_wiki in the workspace
        — narrows server-side instead of paging through everything and filtering
        client-side, which silently truncates at ``per_page``.
        """
        json = (
            {
                "item_filter": {"item_type": item_type, **(filters or {})},
                "projection": {"include": projection or ["name"]},
                "pagination": {"per_page": per_page, "page": 1},
            },
        )
        response = await self._request(
            "post",
            "/catalog/search",
            json=convert_objectid_to_str(json),
            headers=self._build_headers(token),
        )
        response.raise_for_status()
        items = response.json().get("items", []) or []
        return [it.get("item", it) if isinstance(it, dict) else it for it in items]
