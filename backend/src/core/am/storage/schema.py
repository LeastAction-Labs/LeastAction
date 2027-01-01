# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""FileStore interface — replaces the old S3-only storage layer.

Every document binary (uploads and the files agents produce) now lives in a
*team's own* connected Google Drive or OneDrive account
rather than infrastructure we run — one connection per team, connected the same
way as every other connector (Gmail, GitHub, Drive-for-ingestion). A flat object
key isn't enough to find something again: two teams can each have their own
Drive-backed store, so resolving a read means knowing *which team's* connection
a file lives in, not just its id. ``StorageRef`` carries that; it is what gets
persisted on catalog items in place of the old ``s3_key*`` strings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class StorageRef:
    provider: str  # "gdrive" | "onedrive"
    file_id: str
    owner_team_laui: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "file_id": self.file_id,
            "owner_team_laui": self.owner_team_laui,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> StorageRef | None:
        if not d or not d.get("file_id"):
            return None
        return cls(
            provider=d["provider"],
            file_id=d["file_id"],
            owner_team_laui=d.get("owner_team_laui") or "",
        )


class FileStore(Protocol):
    """Implemented by :class:`GoogleDriveStore` and :class:`OneDriveStore`. Each
    instance is bound to one team's connected account — there is no shared
    bucket, so every write is scoped to whichever team's store this is."""

    async def apresign_put(
        self,
        filename: str,
        content_type: str | None = None,
        size_hint: int | None = None,
    ) -> dict[str, Any]:
        """Reserve a file in the bound account and return a browser-direct upload
        target: ``{url, method, headers, ref}`` where ``ref`` is the new
        :class:`StorageRef` (as a dict) to persist on the owning catalog item
        once the PUT completes. The id is allocated up front (a metadata-only
        placeholder is created before the upload session starts) so, unlike a
        provider's own upload-session response, the caller never has to wait for
        the PUT to finish to know what it wrote. ``size_hint``, when known,
        lets the returned headers include a Content-Range covering the whole
        file, which both providers' upload-session protocols expect for a
        single-shot PUT."""
        ...

    async def aput_bytes(
        self, filename: str, data: bytes, content_type: str | None = None
    ) -> StorageRef:
        """Server-side write of a NEW file (e.g. a converted PDF) — no browser
        involved."""
        ...

    async def aupdate_bytes(
        self, ref: StorageRef, data: bytes, content_type: str | None = None
    ) -> None:
        """Overwrite an EXISTING file's content in place — e.g. rebuilding a
        template's anchored binary after a field is renamed. Distinct from
        :meth:`aput_bytes` so repeated rebuilds don't leave orphan files behind
        in the connected account the way always minting a new id would."""
        ...

    async def aget_bytes(self, ref: StorageRef) -> bytes: ...

    async def ahead(self, ref: StorageRef) -> dict[str, Any] | None:
        """Existence + size check, or ``None`` if the object isn't there / isn't
        finished uploading yet."""
        ...

    async def adelete(self, ref: StorageRef) -> None: ...
