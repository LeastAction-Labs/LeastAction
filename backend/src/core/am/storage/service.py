import base64
import json
import re
import unicodedata

from bson import ObjectId
from fastapi import HTTPException, Request
from pydantic_mongo import PydanticObjectId

from src.common.exceptions import NotFoundError
from src.core.am.config import AMConfig
from src.core.am.connectors.oauth.service import ConnectorOAuthService
from src.core.am.storage.constants import AUTH_FIELD, INLINE_BYTES_MAX, PROVIDER_TYPES, STORAGE_TYPES
from src.core.am.storage.schema import FileStore, StorageRef
from src.core.am.wiki.service import WikiService
from src.core.catalog.api_request import BaseCreateItemRequest, SearchItemsFilter, SearchItemsProjection, SearchRequest
from src.core.catalog.item.schema import Item
from src.core.catalog.orchestrator import ItemOrchestrator
from urllib.parse import quote


class StorageService:

    def __init__(
        self,
        item_orchestrator: ItemOrchestrator,
        wiki_service: WikiService,
        connector_oauth_service: ConnectorOAuthService
    ):
        self.item_orchestrator = item_orchestrator
        self.wiki_service = wiki_service
        self.connector_oauth_service = connector_oauth_service

    def _auth_blob(self, content: dict, item_type: str) -> dict:
        auth = content.get(AUTH_FIELD[item_type])
        if isinstance(auth, str):
            try:
                auth = json.loads(auth or "{}")
            except ValueError:
                auth = {}
        return auth or {}

    def _build_store(
        self, conn: dict, team_laui: PydanticObjectId, folder_id: str | None = None
    ) -> FileStore:
        item_type = conn.get("item_type") or ""
        spec = STORAGE_TYPES.get(item_type)
        if not spec:
            raise RuntimeError(f"unknown storage connection type {item_type!r}")
        _auth_field, store_cls, folder_field = spec
        content = conn.get("content") or {}
        folder_id = folder_id or content.get(folder_field) or None
        refresh_token = self._auth_blob(content, item_type).get("refresh_token")
        # this errors was in previous implementaton too
        return store_cls(refresh_token, str(team_laui), self.connector_oauth_service, folder_id)

    async def _connections_folder(self, team: Item) -> PydanticObjectId:
        folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(
                item_type="folder.connection",
                **{
                    "name": "Connections",
                    "parent_laui": ObjectId(team.laui),
                    "project_laui": team.project_laui,
                    "account_laui": team.account_laui
                }
            )
        )
        return folder

    async def storage_connections(
        self, team_laui: PydanticObjectId, purpose: str, provider: str | None = None,
    ) -> list[dict]:
        team = await self.item_orchestrator.catalog_service.find_item(team_laui)
        folder = await self._connections_folder(team)
        candidates = []
        storage_connection_types = list(AUTH_FIELD.keys())
        items = (await self.item_orchestrator.search(
            SearchRequest(
                item_filter=SearchItemsFilter(
                    item_types=storage_connection_types,
                    parent_laui=folder
                ),
                projection=SearchItemsProjection(
                    include=["content"]
                )
            )
        )).items
        if items:
            candidates = [
                c for c in items
                if getattr(c, "content", {}).get("purpose") in (purpose, "both")
            ]
        if provider:
            valid = PROVIDER_TYPES.get(provider)
            if not valid:
                raise HTTPException(status_code=400, detail=f"unknown storage provider {provider!r}")
            candidates = [c for c in candidates if c.item_type in valid]
        # If a team reconnected a different provider for the same purpose, both
        # connection items still exist (different item_type/name) — the most
        # recently created one is the one new writes should use.
        candidates.sort(key=lambda c: getattr(c, "created_at", ""), reverse=True)
        return [candidate.model_dump() for candidate in candidates]

    def provider_of(self, conn: dict) -> str | None:
        for name, types in PROVIDER_TYPES.items():
            if conn.get("item_type") in types:
                return name
        return None

    def refresh_token_of(self, conn: dict) -> str | None:
        item_type = conn.get("item_type") or ""
        if item_type not in AUTH_FIELD:
            return None
        return self._auth_blob(conn.get("content") or {}, item_type).get("refresh_token")

    async def get_store_for_team_optional(
        self,
        team_laui: PydanticObjectId,
        purpose: str,
        provider: str | None = None,
        folder_id: str | None = None,
    ) -> FileStore | None:
        """The team's store for ``purpose``, or ``None`` when nothing is connected.

        For the callers that have somewhere else to put the bytes — an upload keeps
        them inline on the catalog item instead (see ``storage.util.inline_body``), so
        a team that has not connected Drive/OneDrive yet can still hand an agent a
        file. Callers with no fallback want :func:`get_store_for_team`, which raises
        the actionable 400 instead.
        """
        candidates = await self.storage_connections(team_laui, purpose, provider)
        if not candidates:
            return None
        return self._build_store(candidates[0], team_laui, folder_id)

    def not_connected(self, purpose: str, provider: str | None = None) -> HTTPException:
        """The one wording for "this team has no storage connected" — the frontend
        matches on it (``isStorageNotConnected``) to show an actionable panel."""
        which = f"{provider} " if provider else ""
        return HTTPException(
            status_code=400,
            detail=f"Connect a {which}{purpose} storage provider (Google Drive or OneDrive) for this "
                   "team in Settings -> Connectors before this can proceed.",
        )

    async def get_store_for_team(
        self,
        team_laui: PydanticObjectId,
        purpose: str,
        provider: str | None = None,
        folder_id: str | None = None,
    ) -> FileStore:
        store = await self.get_store_for_team_optional(team_laui, purpose, provider, folder_id)
        if store is None:
            raise self.not_connected(purpose, provider)
        return store

    # purpose param was unsused before too
    async def get_store_for_ref(self, ref: StorageRef, purpose: str) -> FileStore:
        team = await self.item_orchestrator.catalog_service.find_item(ObjectId(ref.owner_team_laui))
        folder = await self._connections_folder(team)
        valid_types = PROVIDER_TYPES.get(ref.provider, ())
        try:
            connection = await self.item_orchestrator.search_item(
                SearchRequest(
                    item_filter=SearchItemsFilter(
                        item_types=list(valid_types),
                        parent_laui=folder
                    ),
                    projection=SearchItemsProjection(
                        include=["content"]
                    )
                )
            )
            return self._build_store(connection.model_dump(), ObjectId(ref.owner_team_laui))
        except NotFoundError:
            raise HTTPException(
                status_code=409,
                detail="This document's original storage connection is no longer available "
                       "(the team disconnected that storage provider).",
            )

    def content_disposition(self, filename: str, disposition: str = "attachment") -> str:
        """Build a Content-Disposition value that survives non-ASCII filenames (em
        dashes, smart quotes are routine in document names). ASCII fallback in
        `filename=`, the exact name RFC 5987-encoded in `filename*=`, which every
        current browser prefers. ``disposition`` is "attachment" (download) or
        "inline" (render in-browser, e.g. the docx/PDF viewer)."""
        stem, _, ext = filename.rpartition(".")
        if not stem:  # no extension
            stem, ext = filename, ""

        def _ascii(s: str) -> str:
            s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
            s = re.sub(r'[\\"\r\n]', "", s)
            return re.sub(r"\s+", " ", s).strip(" .")

        ascii_name = _ascii(stem) or "document"
        if ext:
            ascii_name += f".{_ascii(ext) or 'bin'}"
        return (
            f'{disposition}; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(filename, safe='')}"
        )

    # ── inline (no connected storage) ───────────────────────────────────────────
    #
    # A team with no Drive/OneDrive connected still has to be able to hand an agent
    # a file. There is nowhere to put the bytes, so they go where the item already
    # lives: base64 in the doc_wiki's own ``body`` (in Mongo, via the catalog), which
    # ``docs.fields.document_bytes`` has always read as one of its three storage
    # paths. Nothing downstream needs to know which path a document took — reading
    # text, sectioning and marking all resolve the bytes through that one function.

    def inline_body(self, filename: str, raw: bytes, content_type: str | None = None) -> dict:
        """Pack ``raw`` into a doc_wiki ``body`` payload → ``{body, content_type, note}``.

        The original file when it fits in ``body``; otherwise the text extracted from
        it, stored as ``text/plain`` so ``_text_filename``/``extract_text`` read the
        stored bytes for what they now are. The text copy keeps the document readable
        and searchable — what it loses is Word fidelity, so field marking (which needs
        a real ``.docx`` to anchor on) is not available for it.

        Raises ``ValueError`` when neither is possible (a large binary with no
        extractable text) — the caller has nothing to store and must say so.
        """
        if len(raw) <= INLINE_BYTES_MAX:
            return {
                "body": base64.b64encode(raw).decode("ascii"),
                "content_type": content_type or "application/octet-stream",
                "note": None,
            }

        try:
            text = self.wiki_service.extract_text(filename or "document", raw)
        except ValueError as e:
            raise ValueError(
                f"{filename} is too large to store without a connected Drive/OneDrive, and "
                f"its text could not be extracted to store instead ({e}). Connect storage "
                "for this team in Settings -> Connectors, or upload a smaller file."
            ) from None
        if not text.strip():
            raise ValueError(
                f"{filename} is too large to store without a connected Drive/OneDrive and "
                "contains no extractable text (a scanned document, most likely). Connect "
                "storage for this team in Settings -> Connectors and upload it again."
            )
        data = text.encode("utf-8")[:INLINE_BYTES_MAX]
        truncated = len(data) < len(text.encode("utf-8"))
        return {
            "body": base64.b64encode(data).decode("ascii"),
            "content_type": "text/plain",
            "note": (
                f"{filename} was too large to keep in full, so its extracted text was stored "
                + ("(truncated) " if truncated else "")
                + "instead of the original file. An agent can read and search it; the Word "
                "layout is gone, so fields cannot be marked on it. Connect a Drive/OneDrive "
                "for this team in Settings -> Connectors to store originals."
            ),
        }


def get_storage_service(request: Request) -> StorageService:
    return request.app.state.storage_service
