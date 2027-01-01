# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Catalog access for staging code, always with the permissions of the token's owner."""

import os
import time
from typing import Any

import requests


class CatalogError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class CatalogClient:
    # New folders get their owner a moment after they are created, so the first
    # child of a new folder can be refused for a few seconds.
    GRANT_RETRY_SECONDS = 10

    def __init__(self, token: str, session: requests.Session | None = None, timeout: float = 30):
        if not token:
            raise CatalogError("No user access token was passed to the action")
        host = os.getenv("BACKEND_HOST", "backend")
        self.base_url = f"http://{host}:8000/api/v1"
        self.headers = {"Cookie": f"frontend_token={token}", "Content-Type": "application/json"}
        self.http = session or requests.Session()
        self.timeout = timeout

    def _call(self, method: str, path: str, timeout: float | None = None, **kwargs) -> Any:
        timeout = timeout or self.timeout
        try:
            response = self.http.request(
                method, f"{self.base_url}{path}", headers=self.headers, timeout=timeout, **kwargs
            )
        except requests.Timeout as e:
            raise CatalogError(f"No answer after {timeout:g} seconds") from e
        except requests.RequestException as e:
            raise CatalogError("LeastAction's API could not be reached") from e
        if response.status_code not in (200, 201):
            raise CatalogError(_error_text(response), response.status_code)
        return response.json()

    def get(self, laui: str) -> dict[str, Any]:
        item = self._call("GET", "/catalog/get", params={"item_laui": laui, "is_deleted": False})
        item["laui"] = str(item.get("laui") or item.get("_id") or laui)
        return item

    def search(
        self, item_type: str, include: list[str] | None = None, **filters
    ) -> list[dict[str, Any]]:
        """Every item the user can view that matches the filters.

        The API's name filter is a "contains" match; a `name` given here is matched exactly.
        """
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            data = self._call(
                "POST",
                "/catalog/search",
                json={
                    "item_filter": {"item_type": item_type, **filters},
                    "pagination": {"page": page, "per_page": 1000},
                    "projection": {"include": ["name", "parent_laui", *(include or [])]},
                },
            )
            items.extend(data.get("items", []))
            if not (data.get("pagination") or {}).get("has_next"):
                break
            page += 1
        for item in items:
            item["laui"] = str(item.get("laui") or item.get("_id"))
        if filters.get("name"):
            items = [item for item in items if item.get("name") == filters["name"]]
        return items

    def child(self, item_type: str, parent_laui: str, name: str) -> dict[str, Any] | None:
        items = self.search(item_type, name=name, parent_laui=parent_laui)
        return items[0] if items else None

    def find_task(self, name: str, project: dict[str, Any], partition: str) -> dict | None:
        """The task with this unique key, also when it is in the trash."""
        data = self._call(
            "POST",
            "/catalog/search",
            json={
                "item_filter": {
                    "item_type": "task",
                    "name": name,
                    "project_laui": project["laui"],
                    "account_laui": project["account_laui"],
                    "partition": partition,
                    "get_by_pk": True,
                },
                "pagination": {},
                "projection": {
                    "include": ["name", "parent_laui", "state", "deleted_at", "start_date"]
                },
            },
        )
        items = data.get("items", [])
        if not items:
            return None
        items[0]["laui"] = str(items[0].get("laui") or items[0].get("_id"))
        return items[0]

    def find_named(
        self, item_type: str, name: str, project_laui: str, include: list[str] | None = None
    ) -> dict[str, Any]:
        """Find an item by name, looking in this project first, then everywhere."""
        items = self.search(item_type, include=["project_laui", *(include or [])], name=name)
        if not items:
            raise CatalogError(f"No {item_type} named '{name}' that you can view")
        own = [item for item in items if str(item.get("project_laui")) == project_laui]
        candidates = own or items
        if len(candidates) > 1 and item_type == "connection":
            raise CatalogError(
                f"{len(candidates)} connections are named '{name}'; give each a unique name"
            )
        return candidates[0]

    def save(self, body: dict[str, Any]) -> str:
        """Create the item, or update the one with the same key. Returns its laui."""
        path = "/task" if body["item_type"] == "task" else "/catalog/create"
        deadline = time.monotonic() + self.GRANT_RETRY_SECONDS
        while True:
            try:
                return str(self._call("POST", path, json=body)["item_laui"])
            except CatalogError as e:
                if e.status_code != 403 or time.monotonic() >= deadline:
                    raise
                time.sleep(0.5)

    def ensure(self, body: dict[str, Any]) -> str:
        """Return the existing item with this name in this parent, or create it."""
        existing = self.child(body["item_type"], body["parent_laui"], body["name"])
        return existing["laui"] if existing else self.save(body)

    def run_sync_action(self, request: dict[str, Any], timeout: float | None = None) -> Any:
        return self._call("POST", "/action/sync", timeout, json=request)["result"]

    def run_task(self, task_laui: str) -> None:
        self._call("POST", "/task", json={"item_type": "task", "item_laui": task_laui})


def _error_text(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"{response.status_code}: {response.text[:300]}"
    detail = body.get("detail") if isinstance(body, dict) else body
    message = body.get("message") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        message = message or detail.get("message")
        detail = detail.get("detail")
    return " ".join(str(part) for part in (message, detail) if part) or str(response.status_code)
