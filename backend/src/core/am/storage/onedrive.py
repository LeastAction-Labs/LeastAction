# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Microsoft OneDrive-backed FileStore (Microsoft Graph), the OneDrive analog of
GoogleDriveStore. One instance is bound to one user's connected account.

Scope: ``Files.ReadWrite`` — Graph has no per-app-created-files-only scope
equivalent to Drive's ``drive.file``, so this can see the rest of the user's
OneDrive too; we only ever address files by the ids we create, never browse.

Same two-step placeholder-then-upload-session dance as Drive, for the same
reason: an id has to exist before a browser can be handed something to PUT into.
"""

from __future__ import annotations

from typing import Any

import httpx

from src.core.am.connectors.oauth.service import ConnectorOAuthService
from src.core.am.storage.drive_constants import DOCX_MIME
from src.core.am.storage.schema import StorageRef
from src.common.logger.logger import log_error

_GRAPH = "https://graph.microsoft.com/v1.0"


class OneDriveStore:
    def __init__(
        self,
        refresh_token: str,
        owner_team_laui: str,
        connector_oauth_service: ConnectorOAuthService,
        folder_id: str | None = None,
    ):
        self.refresh_token = refresh_token
        self.owner_team_laui = owner_team_laui
        self.folder_id = folder_id
        self._access_token: str | None = None
        self.connector_oauth_service = connector_oauth_service
        self._oauth_provider = "microsoft"

    async def _token(self) -> str:
        if not self._access_token:
            p = self.connector_oauth_service.get_provider(self._oauth_provider)
            self.connector_oauth_service.require_app(
                p
            )  # a missing install-level app is a config error, not a 502
            token = (await self.connector_oauth_service.refresh_tokens(p, self.refresh_token)).get(
                "access_token"
            )
            if not token:
                raise RuntimeError(
                    f"{p.display_name} returned no access token for the one drive connection"
                )
            return token
        return self._access_token

    def _content_url(self, filename: str) -> str:
        parent = f"items/{self.folder_id}" if self.folder_id else "root"
        return f"{_GRAPH}/me/drive/{parent}:/{filename}:/content"

    async def _create_placeholder(self, filename: str) -> str:
        """0-byte file so its id exists before any real content is written."""
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.put(
                self._content_url(filename),
                params={"@microsoft.graph.conflictBehavior": "rename"},
                headers={"Authorization": f"Bearer {await self._token()}"},
                content=b"",
            )
        if r.status_code >= 400:
            raise RuntimeError(
                f"OneDrive placeholder create failed: {r.status_code} {r.text[:200]}"
            )
        return r.json()["id"]

    async def apresign_put(
        self,
        filename: str,
        content_type: str | None = None,
        size_hint: int | None = None,
    ) -> dict[str, Any]:
        file_id = await self._create_placeholder(filename)
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(
                f"{_GRAPH}/me/drive/items/{file_id}/createUploadSession",
                json={"item": {"@microsoft.graph.conflictBehavior": "replace"}},
                headers={"Authorization": f"Bearer {await self._token()}"},
            )
        if r.status_code >= 400:
            raise RuntimeError(f"OneDrive upload session failed: {r.status_code} {r.text[:200]}")
        upload_url = r.json().get("uploadUrl")
        if not upload_url:
            raise RuntimeError("OneDrive did not return an uploadUrl")
        ref = StorageRef("onedrive", file_id, self.owner_team_laui)
        # The upload-session PUT is unauthenticated (the URL itself is the
        # credential) and Graph requires Content-Range for every PUT into it,
        # even a single-shot whole-file one.
        put_headers: dict[str, str] = {}
        if size_hint:
            put_headers["Content-Range"] = f"bytes 0-{size_hint - 1}/{size_hint}"
        return {"url": upload_url, "method": "PUT", "headers": put_headers, "ref": ref.to_dict()}

    async def aput_bytes(
        self, filename: str, data: bytes, content_type: str | None = None
    ) -> StorageRef:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.put(
                self._content_url(filename),
                params={"@microsoft.graph.conflictBehavior": "rename"},
                headers={
                    "Authorization": f"Bearer {await self._token()}",
                    "Content-Type": content_type or DOCX_MIME,
                },
                content=data,
            )
        if r.status_code >= 400:
            raise RuntimeError(f"OneDrive upload failed: {r.status_code} {r.text[:200]}")
        return StorageRef("onedrive", r.json()["id"], self.owner_team_laui)

    async def aupdate_bytes(
        self, ref: StorageRef, data: bytes, content_type: str | None = None
    ) -> None:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.put(
                f"{_GRAPH}/me/drive/items/{ref.file_id}/content",
                headers={
                    "Authorization": f"Bearer {await self._token()}",
                    "Content-Type": content_type or DOCX_MIME,
                },
                content=data,
            )
        if r.status_code >= 400:
            raise RuntimeError(f"OneDrive upload failed: {r.status_code} {r.text[:200]}")

    async def aget_bytes(self, ref: StorageRef) -> bytes:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.get(
                f"{_GRAPH}/me/drive/items/{ref.file_id}/content",
                headers={"Authorization": f"Bearer {await self._token()}"},
                follow_redirects=True,
            )
        if r.status_code >= 400:
            raise RuntimeError(f"OneDrive download failed: {r.status_code} {r.text[:200]}")
        return r.content

    async def ahead(self, ref: StorageRef) -> dict[str, Any] | None:
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.get(
                    f"{_GRAPH}/me/drive/items/{ref.file_id}",
                    params={"$select": "id,size,file"},
                    headers={"Authorization": f"Bearer {await self._token()}"},
                )
            if r.status_code >= 400:
                return None
            data = r.json()
            size = int(data.get("size") or 0)
            if size <= 0:
                return None
            return {"size": size, "content_type": (data.get("file") or {}).get("mimeType")}
        except Exception:
            return None

    async def adelete(self, ref: StorageRef) -> None:
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                await c.delete(
                    f"{_GRAPH}/me/drive/items/{ref.file_id}",
                    headers={"Authorization": f"Bearer {await self._token()}"},
                )
        except Exception as e:  # noqa: BLE001
            log_error("am", "am.storage", "onedrive.delete", f"{ref.file_id}: {e}")
