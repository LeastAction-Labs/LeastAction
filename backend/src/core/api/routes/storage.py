# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Binary storage — the one place a document's actual bytes go.

Every upload (a source document an agent reads) and every binary an agent
produces lives in the owning team's connected Google Drive or OneDrive
account, never in our own infrastructure and never S3. ``get_store_for_team``/
``get_store_for_ref`` (``src/core/am/storage/service.py``) resolve which of those
two providers a team is using; this router is just the HTTP surface over
``FileStore.aput_bytes``/``aget_bytes``.

A team that has connected NEITHER provider is the one exception: an upload then
has nowhere to go, so the bytes come back base64 for the caller to persist on
the catalog item itself (``storage.util.inline_body``) rather than the upload
being refused. Nothing else changes: reading a document resolves its bytes
through ``docs.fields.document_bytes``, which reads that inline copy the same
way it reads a file in Drive.

The two operations here — write new bytes, read bytes back by reference — are
everything a caller needs. Persisting the resulting ``StorageRef`` on a
catalog item (``storage_ref``) is the caller's job via the generic catalog API,
same as any other field.
"""

from bson.objectid import ObjectId
from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.session_context import get_session_id
from src.core.am.connectors.oauth.schema import OAuthError
from src.core.am.connectors.oauth.service import ConnectorOAuthService, get_connector_oauth_service
from src.core.am.storage.schema import StorageRef
from src.core.am.storage.service import StorageService, get_storage_service

storage_router = APIRouter()


@storage_router.post("/storage/upload")
async def upload_binary(
    file: UploadFile,
    team_laui: str = Form(...),
    purpose: str = Form("input"),
    allow_inline: bool = Form(True),
    storage_service: StorageService = Depends(get_storage_service),
) -> dict:
    """Write a file for the team and return where it went, for the caller to
    persist on the owning catalog item (this endpoint doesn't touch catalog
    items itself).

    Two outcomes, and the caller stores whichever came back:

    * ``stored: "storage"`` — the team has a Drive/OneDrive connected for
      ``purpose``: the bytes are there, and ``storage_ref`` is the reference to
      persist on the item's ``storage_ref`` field.
    * ``stored: "inline"`` — nothing is connected, so there is nowhere to put a
      file. Rather than refuse the upload, the bytes come back as ``body``
      (base64) to persist on the item itself — Mongo, via the catalog — which
      ``docs.fields.document_bytes`` reads exactly like a stored file. Persist
      the returned ``content_type`` too: a file too large for ``body`` is
      reduced to its extracted text (``text/plain``), and ``note`` says so.

    Either way the document ends up readable by ``read_document`` and, once the
    caller vectorises it, searchable by ``search_wiki`` — an agent never has to
    know which path a file took. Pass ``allow_inline=false`` to get the old
    behaviour (a 400 pointing at Settings -> Connectors) when a caller genuinely
    needs the file in the team's own storage.
    """
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="empty file")
    store = await storage_service.get_store_for_team_optional(ObjectId(team_laui), purpose)
    if store is None:
        if not allow_inline:
            raise storage_service.not_connected(purpose)
        try:
            packed = storage_service.inline_body(file.filename or "upload", raw, file.content_type)
        except ValueError as e:
            raise HTTPException(status_code=413, detail=str(e)) from None
        return {"storage_ref": None, "stored": "inline", "size_bytes": len(raw), **packed}
    ref = await store.aput_bytes(file.filename or "upload", raw, file.content_type)
    return {"storage_ref": ref.to_dict(), "stored": "storage", "size_bytes": len(raw)}


@storage_router.get("/storage/fetch")
async def fetch_binary(
    provider: str,
    file_id: str,
    owner_team_laui: str,
    purpose: str = "input",
    storage_service: StorageService = Depends(get_storage_service),
) -> Response:
    """Read a file back by its ``StorageRef``. ``purpose`` picks which of the
    team's connections to resolve through when more than one provider has
    ever been connected (see ``get_store_for_ref``)."""
    ref = StorageRef(provider=provider, file_id=file_id, owner_team_laui=owner_team_laui)
    store = await storage_service.get_store_for_ref(ref, purpose)
    try:
        data = await store.aget_bytes(ref)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"could not read file: {e}") from None
    return Response(content=data, media_type="application/octet-stream")


@storage_router.get("/storage/destinations")
async def list_destinations(
    team_laui: PydanticObjectId,
    purpose: str = "output",
    storage_service: StorageService = Depends(get_storage_service),
) -> dict:
    conns = await storage_service.storage_connections(team_laui, purpose)
    out = []
    for c in conns:
        provider = storage_service.provider_of(c)
        if not provider:
            continue
        content = c.get("content") or {}
        out.append(
            {
                "provider": provider,
                "connection_laui": str(c.get("laui")),
                "name": c.get("name"),
                "default_folder_id": content.get("storage_folder_id")
                or content.get("folder_id")
                or "",
            }
        )
    return {"destinations": out, "session_id": get_session_id()}


class PickerTokenRequest(BaseModel):
    team_laui: PydanticObjectId
    provider: str  # "gdrive" | "onedrive"
    purpose: str = "output"
    resource: str | None = None
    personal: bool = False


@storage_router.post("/storage/picker-token")
async def picker_token(
    body: PickerTokenRequest,
    storage_service: StorageService = Depends(get_storage_service),
    connector_oauth_service: ConnectorOAuthService = Depends(get_connector_oauth_service),
) -> dict:
    conns = await storage_service.storage_connections(body.team_laui, body.purpose, body.provider)
    if not conns:
        raise HTTPException(
            status_code=400,
            detail=f"This team has no {body.provider} {body.purpose} storage connected.",
        )
    refresh = storage_service.refresh_token_of(conns[0])
    if not refresh:
        raise HTTPException(
            status_code=409,
            detail="That storage connection is not authorized — reconnect it in "
            "Settings -> Connectors.",
        )
    try:
        p = connector_oauth_service.get_provider(
            "google" if body.provider == "gdrive" else "microsoft"
        )
        connector_oauth_service.require_app(p)
        tokens = await connector_oauth_service.refresh_tokens(
            p,
            refresh,
            resource=body.resource,
            personal=body.personal,
        )
    except OAuthError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if not tokens.get("access_token"):
        raise HTTPException(status_code=502, detail="provider returned no access token")
    return {
        "access_token": tokens["access_token"],
        "token_expiry": tokens.get("token_expiry"),
        "session_id": get_session_id(),
    }
