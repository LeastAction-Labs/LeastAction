# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Google Drive-backed FileStore. One instance is bound to one user's connected
Drive account (via their stored refresh token) — there is no shared bucket.

Uses the ``drive.file`` scope: the app only ever sees files it created itself,
never the rest of the user's Drive. Plain REST calls via httpx (no google-api
client), matching the existing Drive-ingestion connector's approach.

Unlike S3, Drive only assigns a file id once a file exists, so a browser-direct
upload can't "presign" a key chosen up front the way S3 does. We work around
this by creating a metadata-only placeholder first (one small server-side call)
so the id is known immediately, then opening a resumable-upload session against
that id for the browser to PUT bytes into.
"""

from __future__ import annotations

from typing import Any

import httpx

from src.core.am.config import AMConfig
from src.core.am.connectors.oauth.service import ConnectorOAuthService
from src.core.am.storage.drive_constants import DOCX_MIME
from src.core.am.storage.schema import StorageRef
from src.common.logger.logger import log_error

_FILES = "https://www.googleapis.com/drive/v3/files"
_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"

# Google-native types have no downloadable bytes — they must be exported. Each
# target is one a text extractor can actually read (see ``wiki/parse.py``):
# Docs → .docx, Sheets → .csv, Slides → .pdf. Drawings/Forms have no useful
# text projection and are deliberately absent.
_EXPORT_MIME = {
    "application/vnd.google-apps.document": DOCX_MIME,
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "application/pdf",
}


class GoogleDriveStore:
    def __init__(
        self,
        cfg: AMConfig,
        refresh_token: str,
        owner_team_laui: str,
        connector_oauth_service: ConnectorOAuthService,
        folder_id: str | None = None,
    ):
        self.cfg = cfg
        self.refresh_token = refresh_token
        self.owner_team_laui = owner_team_laui
        self.folder_id = folder_id
        self.connector_oauth_service = connector_oauth_service
        self._access_token: str | None = None
        self._oauth_provider = "google"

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
                    f"{p.display_name} returned no access token for the google drive connection"
                )
            return token
        return self._access_token

    async def _create_placeholder(self, filename: str) -> str:
        """Metadata-only file so its id exists before any content is written."""
        body: dict[str, Any] = {"name": filename}
        if self.folder_id:
            body["parents"] = [self.folder_id]
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(
                _FILES,
                json=body,
                params={"fields": "id"},
                headers={"Authorization": f"Bearer {await self._token()}"},
            )
        if r.status_code >= 400:
            raise RuntimeError(f"Drive file create failed: {r.status_code} {r.text[:200]}")
        return r.json()["id"]

    async def apresign_put(
        self,
        filename: str,
        content_type: str | None = None,
        size_hint: int | None = None,
    ) -> dict[str, Any]:
        ct = content_type or DOCX_MIME
        file_id = await self._create_placeholder(filename)
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.patch(
                f"{_UPLOAD}/{file_id}",
                params={"uploadType": "resumable"},
                headers={
                    "Authorization": f"Bearer {await self._token()}",
                    "X-Upload-Content-Type": ct,
                },
            )
        if r.status_code >= 400 or "Location" not in r.headers:
            raise RuntimeError(f"Drive resumable session failed: {r.status_code} {r.text[:200]}")
        ref = StorageRef("gdrive", file_id, self.owner_team_laui)
        put_headers = {"Content-Type": ct}
        if size_hint:
            put_headers["Content-Range"] = f"bytes 0-{size_hint - 1}/{size_hint}"
        return {
            "url": r.headers["Location"],
            "method": "PUT",
            "headers": put_headers,
            "ref": ref.to_dict(),
        }

    async def _upload_content(self, file_id: str, data: bytes, content_type: str | None) -> None:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.patch(
                f"{_UPLOAD}/{file_id}",
                params={"uploadType": "media"},
                headers={
                    "Authorization": f"Bearer {await self._token()}",
                    "Content-Type": content_type or DOCX_MIME,
                },
                content=data,
            )
        if r.status_code >= 400:
            raise RuntimeError(f"Drive upload failed: {r.status_code} {r.text[:200]}")

    async def aput_bytes(
        self, filename: str, data: bytes, content_type: str | None = None
    ) -> StorageRef:
        file_id = await self._create_placeholder(filename)
        await self._upload_content(file_id, data, content_type)
        return StorageRef("gdrive", file_id, self.owner_team_laui)

    async def aupdate_bytes(
        self, ref: StorageRef, data: bytes, content_type: str | None = None
    ) -> None:
        await self._upload_content(ref.file_id, data, content_type)

    async def aget_bytes(self, ref: StorageRef) -> bytes:
        auth = {"Authorization": f"Bearer {await self._token()}"}
        async with httpx.AsyncClient(timeout=60) as c:
            # A Google-native file (Doc, Sheet, Slides) has no bytes of its own, so
            # `alt=media` 403s on it — it has to be EXPORTED to a real format. A
            # document created in Drive rather than uploaded to it is the common
            # case for a term sheet someone drafted in Google Docs, and it used to
            # fail here with an opaque 403.
            meta = await c.get(
                f"{_FILES}/{ref.file_id}",
                params={"fields": "mimeType"},
                headers=auth,
            )
            mime = (meta.json() or {}).get("mimeType", "") if meta.status_code < 400 else ""
            if mime.startswith("application/vnd.google-apps."):
                export_to = _EXPORT_MIME.get(mime)
                if not export_to:
                    raise RuntimeError(
                        f"'{mime}' cannot be exported to a readable file — open it in "
                        "Drive and save it as .docx or .pdf."
                    )
                r = await c.get(
                    f"{_FILES}/{ref.file_id}/export",
                    params={"mimeType": export_to},
                    headers=auth,
                )
            else:
                r = await c.get(
                    f"{_FILES}/{ref.file_id}",
                    params={"alt": "media"},
                    headers=auth,
                )
        if r.status_code >= 400:
            raise RuntimeError(f"Drive download failed: {r.status_code} {r.text[:200]}")
        return r.content

    async def ahead(self, ref: StorageRef) -> dict[str, Any] | None:
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.get(
                    f"{_FILES}/{ref.file_id}",
                    params={"fields": "id,size,mimeType"},
                    headers={"Authorization": f"Bearer {await self._token()}"},
                )
            if r.status_code >= 400:
                return None
            data = r.json()
            # The placeholder exists the instant it's created, before the browser's
            # PUT lands — size > 0 is the only signal content has actually arrived.
            size = int(data.get("size") or 0)
            if size <= 0:
                return None
            return {"size": size, "content_type": data.get("mimeType")}
        except Exception:
            return None

    async def adelete(self, ref: StorageRef) -> None:
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                await c.delete(
                    f"{_FILES}/{ref.file_id}",
                    headers={"Authorization": f"Bearer {await self._token()}"},
                )
        except Exception as e:  # noqa: BLE001
            log_error("am", "am.storage", "gdrive.delete", f"{ref.file_id}: {e}")
