# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Google Workspace tools for agents (Drive, Sheets, Docs), over Google's REST APIs.

A third tool source next to our own ``/mcp`` and ``BUILTIN_TOOLS``. There is no
separate Google connection: the team's existing ``connection.drive`` refresh
token (scopes: drive.readonly, drive.file, spreadsheets, documents) is minted
into an access token and sent as the Bearer to Drive v3 / Sheets v4 / Docs v1 —
the same generally-available APIs the Drive sync uses.

Not Google's remote MCP servers (drivemcp/sheetsmcp/docsmcp): those are
Developer-Preview only and return 403 to any project not enrolled. Tool names
are ``<product>__<tool>`` (``gsheets__update_values``) so they never collide
with ours.
"""

from __future__ import annotations

import difflib
from datetime import UTC, datetime
import json
from typing import Any
from urllib.parse import quote

import httpx
from langchain_core.tools import StructuredTool

from src.core.am.connectors.oauth.service import ConnectorOAuthService
from src.core.am.celery.schema import ToolGrant
from src.core.am.storage.constants import AUTH_FIELD
from src.core.celery.client import APIClient

connector_oauth_service = ConnectorOAuthService()

_FILES = "https://www.googleapis.com/drive/v3/files"
_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
_SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
_DOCS = "https://docs.googleapis.com/v1/documents"
_DIFF_CAP = 20_000
_TEXT_CAP = 60_000
_FILE_FIELDS = (
    "id,name,mimeType,modifiedTime,createdTime,webViewLink,parents,size,"
    "owners(displayName,emailAddress),lastModifyingUser(displayName)"
)
_LIST_FIELDS = f"files({_FILE_FIELDS}),nextPageToken"
_DRIVE_ALL = {"supportsAllDrives": "true"}
_NOT_CONNECTED = (
    "Google is not connected for this team. Connect Google Drive in Settings -> "
    "Connectors (and reconnect it if Sheets access was added since), then retry."
)
# Google-native files have no bytes of their own; export them as text.
_EXPORT = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}


def _q(s: str) -> str:
    """Quote a value for a Drive ``q`` string literal."""
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _cap(text: str, cap: int = _TEXT_CAP) -> str:
    return text if len(text) <= cap else text[:cap] + f"\n… truncated at {cap} chars"


def _diff(old: str, new: str, cap: int = _DIFF_CAP) -> str:
    lines = difflib.unified_diff(
        old.splitlines(),
        new.splitlines(),
        "before",
        "now",
        lineterm="",
        n=1,
    )
    return _cap("\n".join(lines), cap)


def _ts(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _search_q(kw: dict) -> str:
    parts = ["trashed = false"]
    if v := kw.get("query"):
        parts.append(f"(name contains {_q(v)} or fullText contains {_q(v)})")
    if v := kw.get("name"):
        parts.append(f"name contains {_q(v)}")
    if v := kw.get("mime_type"):
        parts.append(f"mimeType = {_q(v)}")
    if v := kw.get("folder_id"):
        parts.append(f"{_q(v)} in parents")
    if v := kw.get("modified_after"):
        parts.append(f"modifiedTime > {_q(v)}")
    return " and ".join(parts)


def refresh_token_of(conn: dict) -> str | None:
    item_type = conn.get("item_type") or ""
    if item_type not in AUTH_FIELD:
        return None
    content = conn.get("content") or {}
    auth = content.get(AUTH_FIELD[item_type])
    if isinstance(auth, str):
        try:
            auth = json.loads(auth or "{}")
            return str(auth.get("refresh_token"))
        except ValueError:
            pass


async def _access_token(provider: str, refresh_token: str, label: str) -> str:
    if not refresh_token:
        raise RuntimeError(f"{label} connection has no refresh token")
    p = connector_oauth_service.get_provider(provider)
    connector_oauth_service.require_app(
        p
    )  # a missing install-level app is a config error, not a 502
    token = (await connector_oauth_service.refresh_tokens(p, refresh_token)).get("access_token")
    if not token:
        raise RuntimeError(f"{p.display_name} returned no access token for the {label} connection")
    return token


async def google_access_token(refresh_token: str) -> str:
    return await _access_token("google", refresh_token, "Google Drive")


async def google_access_token_for_team(
    token: str, team_laui: str | None, api_client: APIClient
) -> str | None:
    """Access token from a Google Drive connection the caller can see — the one
    stamped with ``team_laui`` (``_am_team``, set on connect) first, else the
    newest — or None if there is none."""
    conns = await api_client.search_items(
        token,
        "connection.drive",
        per_page=25,
        projection=["laui", "item_type", "content", "created_at"],
    )
    team = str(team_laui) if team_laui else None
    conns.sort(
        key=lambda c: (
            bool(team) and str((c.get("content") or {}).get("_am_team")) == team,
            c.get("created_at") or "",
        ),
        reverse=True,
    )
    for c in conns:
        if rt := refresh_token_of(c):
            return await google_access_token(rt)
    return None


# ---- tool implementations: (client with auth headers, kwargs) -> result ----


async def _json(r: httpx.Response) -> Any:
    r.raise_for_status()
    return r.json() if r.content else {"ok": True}


async def _search_files(c: httpx.AsyncClient, kw: dict) -> Any:
    res = await _json(
        await c.get(
            _FILES,
            params={
                "q": _search_q(kw),
                "fields": _LIST_FIELDS,
                "orderBy": "modifiedTime desc",
                "pageSize": min(int(kw.get("page_size") or 20), 100),
                "includeItemsFromAllDrives": "true",
                **_DRIVE_ALL,
            },
        )
    )
    # Drive answers "no access to this folder" with an empty list, not an error. Open the
    # folder itself so that case raises (404/403 -> _api_error) instead of looking empty.
    if kw.get("folder_id") and not (res or {}).get("files"):
        await _json(
            await c.get(f"{_FILES}/{kw['folder_id']}", params={"fields": "id", **_DRIVE_ALL})
        )
    return res


async def _list_recent_files(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _search_files(c, {"page_size": kw.get("page_size") or 20})


async def _get_file_metadata(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _json(
        await c.get(f"{_FILES}/{kw['file_id']}", params={"fields": _FILE_FIELDS, **_DRIVE_ALL})
    )


async def _read_file_content(c: httpx.AsyncClient, kw: dict) -> Any:
    fid = kw["file_id"]
    m = await _get_file_metadata(c, {"file_id": fid})
    mime = m.get("mimeType") or ""
    if export := _EXPORT.get(mime):
        r = await c.get(f"{_FILES}/{fid}/export", params={"mimeType": export})
    elif mime.startswith("text/") or mime in ("application/json", "application/xml"):
        r = await c.get(f"{_FILES}/{fid}", params={"alt": "media", **_DRIVE_ALL})
    else:
        # ponytail: no pdf/docx text extraction here; the Drive sync indexes those for search_wiki.
        return {
            "name": m.get("name"),
            "mimeType": mime,
            "error": "Can't read this file type as text. For a Google Sheet use "
            "gsheets__get_values; for a Doc use gdocs__read_doc.",
        }
    r.raise_for_status()
    return {"name": m.get("name"), "mimeType": mime, "content": _cap(r.text)}


async def _create_file(c: httpx.AsyncClient, kw: dict) -> Any:
    meta: dict[str, Any] = {"name": kw["name"]}
    if v := kw.get("mime_type"):
        meta["mimeType"] = v
    if v := kw.get("parent_id"):
        meta["parents"] = [v]
    f = await _json(
        await c.post(_FILES, json=meta, params={"fields": "id,name,webViewLink", **_DRIVE_ALL})
    )
    if content := kw.get("content"):
        # Plain text into a Google Doc/Sheet is converted by Drive on upload.
        r = await c.patch(
            f"{_UPLOAD}/{f['id']}",
            params={"uploadType": "media", **_DRIVE_ALL},
            content=content.encode(),
            headers={"Content-Type": "text/plain"},
        )
        r.raise_for_status()
    return f


async def _copy_file(c: httpx.AsyncClient, kw: dict) -> Any:
    body: dict[str, Any] = {}
    if v := kw.get("name"):
        body["name"] = v
    if v := kw.get("parent_id"):
        body["parents"] = [v]
    return await _json(
        await c.post(
            f"{_FILES}/{kw['file_id']}/copy",
            json=body,
            params={"fields": "id,name,webViewLink", **_DRIVE_ALL},
        )
    )


async def _doc_changes(c: httpx.AsyncClient, kw: dict) -> Any:
    file_id, since = kw["file_id"], kw["since"]
    m = await _json(
        await c.get(f"{_FILES}/{file_id}", params={"fields": "name,mimeType,modifiedTime"})
    )
    # ponytail: Google Docs only — binary revisions (pdf/docx) aren't diffed.
    if m.get("mimeType") != "application/vnd.google-apps.document":
        return {
            "name": m.get("name"),
            "modified_time": m.get("modifiedTime"),
            "error": "Only Google Docs can be diffed; read the file instead.",
        }
    revisions = (
        await _json(
            await c.get(
                f"{_FILES}/{file_id}/revisions",
                params={
                    "pageSize": 1000,
                    "fields": "revisions(id,modifiedTime,lastModifyingUser/displayName,exportLinks)",
                },
            )
        )
    ).get("revisions") or []
    cutoff = _ts(since)
    before = [r for r in revisions if _ts(r["modifiedTime"]) <= cutoff]
    after = [r for r in revisions if _ts(r["modifiedTime"]) > cutoff]
    if not after:
        return {
            "name": m.get("name"),
            "changed": False,
            "since": since,
            "modified_time": m.get("modifiedTime"),
        }
    old = ""
    if before and (link := (before[-1].get("exportLinks") or {}).get("text/plain")):
        r = await c.get(link)
        r.raise_for_status()
        old = r.text
    cur = await c.get(f"{_FILES}/{file_id}/export", params={"mimeType": "text/plain"})
    cur.raise_for_status()
    return {
        "name": m.get("name"),
        "changed": True,
        "since": since,
        "new_since_created": not before,
        "editors": sorted(
            {(r.get("lastModifyingUser") or {}).get("displayName") or "?" for r in after}
        ),
        "revisions_since": len(after),
        "diff": _diff(old, cur.text),
    }


async def _read_doc(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _read_file_content(c, {"file_id": kw["document_id"]})


async def _update_doc(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _json(
        await c.post(f"{_DOCS}/{kw['document_id']}:batchUpdate", json={"requests": kw["requests"]})
    )


async def _get_spreadsheet(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _json(
        await c.get(
            f"{_SHEETS}/{kw['spreadsheet_id']}",
            params={
                "fields": "spreadsheetId,properties.title,spreadsheetUrl,"
                "sheets.properties(sheetId,title,index,gridProperties(rowCount,columnCount))",
            },
        )
    )


async def _get_values(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _json(
        await c.get(f"{_SHEETS}/{kw['spreadsheet_id']}/values/{quote(kw['range'], safe='')}")
    )


async def _update_values(c: httpx.AsyncClient, kw: dict) -> Any:
    # USER_ENTERED: "=SUM(A1:A3)" becomes a formula and "2026-09-26" a date,
    # exactly as if typed into the sheet — so this also serves update_formulas.
    return await _json(
        await c.put(
            f"{_SHEETS}/{kw['spreadsheet_id']}/values/{quote(kw['range'], safe='')}",
            params={"valueInputOption": "USER_ENTERED"},
            json={"range": kw["range"], "majorDimension": "ROWS", "values": kw["values"]},
        )
    )


async def _insert_dimension(c: httpx.AsyncClient, kw: dict) -> Any:
    return await _json(
        await c.post(
            f"{_SHEETS}/{kw['spreadsheet_id']}:batchUpdate",
            json={
                "requests": [
                    {
                        "insertDimension": {
                            "range": {
                                "sheetId": int(kw["sheet_id"]),
                                "dimension": kw.get("dimension") or "ROWS",
                                "startIndex": int(kw["start_index"]),
                                "endIndex": int(kw["end_index"]),
                            },
                            "inheritFromBefore": int(kw["start_index"]) > 0,
                        },
                    }
                ]
            },
        )
    )


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required}


_S = {"type": "string"}
_FILE_ID = {"type": "string", "description": "Drive file id (the long string in the file's URL)."}
_SHEET_ID = {
    "type": "string",
    "description": "Spreadsheet id: the part after /d/ in the Sheets URL.",
}
_DOC_ID = {"type": "string", "description": "Document id: the part after /d/ in the Docs URL."}
_RANGE = {
    "type": "string",
    "description": "A1 range with the tab name, e.g. 'Roadmap!A1:H50' or "
    "'Roadmap' for the whole tab. Quote tab names with spaces: "
    "\"'Road map'!A:H\".",
}
_VALUES = {
    "type": "array",
    "items": {"type": "array", "items": {}},
    "description": 'Rows of cell values, e.g. [["Sales", "Asha", "Todo"]].',
}

# name -> (description, input schema, implementation)
_SPECS: dict[str, tuple[str, dict, Any]] = {
    "gdrive__search_files": (
        "Google Drive: search files. `query` matches the name or full text; narrow with `name` "
        "(name contains), `mime_type` (e.g. application/vnd.google-apps.spreadsheet), `folder_id`, "
        "`modified_after` (RFC 3339). Newest first.",
        _obj(
            {
                "query": _S,
                "name": _S,
                "mime_type": _S,
                "folder_id": _S,
                "modified_after": _S,
                "page_size": {"type": "integer"},
            },
            [],
        ),
        _search_files,
    ),
    "gdrive__list_recent_files": (
        "Google Drive: list recently modified files.",
        _obj({"page_size": {"type": "integer"}}, []),
        _list_recent_files,
    ),
    "gdrive__get_file_metadata": (
        "Google Drive: a file's metadata (owner, modifiedTime, last modifier, link).",
        _obj({"file_id": _FILE_ID}, ["file_id"]),
        _get_file_metadata,
    ),
    "gdrive__read_file_content": (
        "Google Drive: read a file's text content (Docs as text, Sheets as CSV of the first tab, "
        "Slides as text, plain-text files).",
        _obj({"file_id": _FILE_ID}, ["file_id"]),
        _read_file_content,
    ),
    "gdrive__create_file": (
        "Google Drive: create a new file, optionally with text content "
        "(mime_type application/vnd.google-apps.document makes a Google Doc).",
        _obj({"name": _S, "mime_type": _S, "parent_id": _S, "content": _S}, ["name"]),
        _create_file,
    ),
    "gdrive__copy_file": (
        "Google Drive: copy a file (e.g. from a template).",
        _obj({"file_id": _FILE_ID, "name": _S, "parent_id": _S}, ["file_id"]),
        _copy_file,
    ),
    "gdrive__doc_changes": (
        "Google Drive: what changed in a Google Doc since a date — a text diff plus who edited it.",
        _obj(
            {
                "file_id": {"type": "string", "description": "Drive file id of a Google Doc."},
                "since": {
                    "type": "string",
                    "description": "ISO date or datetime, e.g. 2026-09-22 or 2026-09-22T09:00:00Z.",
                },
            },
            ["file_id", "since"],
        ),
        _doc_changes,
    ),
    "gdocs__read_doc": (
        "Google Docs: read a document as plain text.",
        _obj({"document_id": _DOC_ID}, ["document_id"]),
        _read_doc,
    ),
    "gdocs__update_doc": (
        "Google Docs: edit a document with Docs API batchUpdate `requests`, e.g. "
        '[{"insertText": {"endOfSegmentLocation": {}, "text": "\\nNew paragraph"}}] to append, or '
        '[{"replaceAllText": {"containsText": {"text": "old", "matchCase": true}, '
        '"replaceText": "new"}}] to replace.',
        _obj(
            {"document_id": _DOC_ID, "requests": {"type": "array", "items": {"type": "object"}}},
            ["document_id", "requests"],
        ),
        _update_doc,
    ),
    "gsheets__get_spreadsheet": (
        "Google Sheets: spreadsheet metadata — title and each tab's name, sheetId and size.",
        _obj({"spreadsheet_id": _SHEET_ID}, ["spreadsheet_id"]),
        _get_spreadsheet,
    ),
    "gsheets__get_values": (
        "Google Sheets: read cell values from a range.",
        _obj({"spreadsheet_id": _SHEET_ID, "range": _RANGE}, ["spreadsheet_id", "range"]),
        _get_values,
    ),
    "gsheets__update_values": (
        "Google Sheets: write cell values to a range (values are parsed as if typed: dates, numbers). "
        "To add a row, write to the first empty row below the table.",
        _obj(
            {"spreadsheet_id": _SHEET_ID, "range": _RANGE, "values": _VALUES},
            ["spreadsheet_id", "range", "values"],
        ),
        _update_values,
    ),
    "gsheets__update_formulas": (
        'Google Sheets: write formulas to a range, e.g. [["=SUM(B2:B10)"]].',
        _obj(
            {"spreadsheet_id": _SHEET_ID, "range": _RANGE, "values": _VALUES},
            ["spreadsheet_id", "range", "values"],
        ),
        _update_values,
    ),
    "gsheets__insert_dimension": (
        "Google Sheets: insert empty rows or columns. `sheet_id` is the tab's numeric sheetId from "
        "gsheets__get_spreadsheet; indexes are 0-based, end exclusive (insert above row 5: start 4, end 5).",
        _obj(
            {
                "spreadsheet_id": _SHEET_ID,
                "sheet_id": {"type": "integer"},
                "dimension": {"type": "string", "enum": ["ROWS", "COLUMNS"]},
                "start_index": {"type": "integer"},
                "end_index": {"type": "integer"},
            },
            ["spreadsheet_id", "sheet_id", "start_index", "end_index"],
        ),
        _insert_dimension,
    ),
}

# Feeds the agent editor's tool picker (routes/agent_task.py).
GOOGLE_TOOLS: dict[str, str] = {name: spec[0] for name, spec in _SPECS.items()}


def _api_error(e: httpx.HTTPStatusError) -> str:
    """Google's own reason, so the model can relay it (API disabled + enable
    link, missing scope, no access to the file)."""
    try:
        err = e.response.json().get("error") or {}
        msg = err.get("message") or e.response.text[:500]
    except ValueError:
        msg = e.response.text[:500]
    hint = ""
    if e.response.status_code == 403 and ("scope" in msg.lower() or "permission" in msg.lower()):
        # A token from before the Sheets/Docs scopes were added reads fine (drive.readonly)
        # but gets "The caller does not have permission" on every write.
        hint = (
            " Either the Google account only has view access to this file, or the Drive "
            "connection predates Sheets/Docs write access — disconnect and reconnect Google "
            "Drive in Settings -> Connectors, granting every permission."
        )
    elif e.response.status_code == 404:
        hint = " The id is wrong or this Google account can't open the file."
    return f"Google API error {e.response.status_code}: {msg}{hint}"


async def google_tools(
    user_token: str,
    api_client: APIClient,
    team_laui: str | None,
    grants: list[ToolGrant] | None,
    on_tool_event,
    guard=None,
    repeats: dict | None = None,
) -> list[StructuredTool]:
    """StructuredTools for every granted ``gdrive__/gsheets__/gdocs__`` name.
    No allowlist, or no Google grant in it, means no Google tools (and no calls)."""
    from src.core.am.celery.engine.tools import _check_constraints, _guarded_call

    wanted = {g.name: g for g in (grants or []) if g.name in _SPECS}
    if not wanted:
        return []

    access_token: str | None = None
    error: str | None = None
    try:
        # ponytail: minted once per run (~1h life); re-mint on 401 if runs outgrow it.
        access_token = await google_access_token_for_team(user_token, team_laui, api_client)
    except Exception as e:  # noqa: BLE001
        error = (
            f"Google token refresh failed: {e}. Reconnect Google Drive in Settings -> Connectors."
        )
    if not access_token:
        error = error or _NOT_CONNECTED

    def _factory(name: str, grant: ToolGrant):
        impl = _SPECS[name][2]

        async def _dispatch(kwargs: dict) -> Any:
            if error:
                return error
            try:
                async with httpx.AsyncClient(
                    timeout=60,
                    headers={"Authorization": f"Bearer {access_token}"},
                ) as c:
                    return await impl(c, kwargs)
            except httpx.HTTPStatusError as e:
                return _api_error(e)

        async def _call(**kwargs: Any) -> str:
            if violation := _check_constraints(kwargs, grant.param_constraints):
                await on_tool_event("call", name, {"args": kwargs, "blocked": True})
                return f"Rejected: {violation}"
            return await _guarded_call(
                name, lambda: _dispatch(kwargs), on_tool_event, guard, kwargs, repeats
            )

        return _call

    return [
        StructuredTool(
            name=name,
            description=_SPECS[name][0],
            args_schema=_SPECS[name][1],
            coroutine=_factory(name, grant),
        )
        for name, grant in wanted.items()
    ]


if __name__ == "__main__":
    d = _diff("a\nb\nc", "a\nB\nc\nd")
    assert "-b" in d and "+B" in d and "+d" in d, d
    assert _diff("", "x" * 50, cap=10).endswith("truncated at 10 chars")
    assert _ts("2026-09-22") < _ts("2026-09-22T09:00:00.000Z")
    assert _q("it's") == r"'it\'s'"
    q = _search_q({"query": "testing LA", "mime_type": "application/vnd.google-apps.spreadsheet"})
    assert q == (
        "trashed = false and (name contains 'testing LA' or fullText contains 'testing LA')"
        " and mimeType = 'application/vnd.google-apps.spreadsheet'"
    ), q
    assert set(GOOGLE_TOOLS) == set(_SPECS) and len(_SPECS) == 14
    assert quote("'Road map'!A:H", safe="") == "%27Road%20map%27%21A%3AH"
    print("ok")
