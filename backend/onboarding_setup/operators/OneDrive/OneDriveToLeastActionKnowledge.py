# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""OneDrive → LeastAction knowledge base (the scheduled sync behind the OneDrive connector).

The OneDrive analog of the Drive connector: it reads the selected OneDrive files and/or
folders (folders are walked recursively via Microsoft Graph), extracts text from each file
(Word/PowerPoint/Excel → Graph's format=pdf conversion then pypdf; PDFs → pypdf; plain
text/markdown/csv → download), and POSTs the documents to the AM `/wiki/ingest` endpoint —
which chunks + embeds them into a Qdrant collection and creates/updates a `doc_wiki`
knowledge card that is immediately searchable via `search_wiki` (so an agent can chat with
the OneDrive contents). Auth is Microsoft OAuth: the connection holds only a refresh token
(JSON blob under `microsoft_auth`); the operator mints a live Graph access token via the AM
`/connectors/oauth/microsoft/token` endpoint so the client secret never reaches the worker.
`recreate=true` on each run rebuilds the collection cleanly so a re-sync never accumulates
duplicate vectors.
"""
operator_type = "OneDrive"

codeblock = {"main.py": '''
import hashlib
import io
import json

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info

_GRAPH = "https://graph.microsoft.com/v1.0"
_MAX_FILES = 200
_TEXT_MIMES = ("text/plain", "text/markdown", "text/csv", "application/json", "text/html")
_OFFICE_MIMES = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
)


def _conn(task_object):
    c = task_object.get("connection", {}) or {}
    if isinstance(c, str):
        c = json.loads(c)
    return c


def _auth_blob(conn):
    auth = conn.get("microsoft_auth")
    if isinstance(auth, str):
        auth = json.loads(auth or "{}")
    return auth or {}


def _access_token(conn, task_object):
    refresh_token = _auth_blob(conn).get("refresh_token")
    if not refresh_token:
        raise RuntimeError("OneDrive connection is missing its Microsoft refresh token")
    base = AMConfig().api_client_base_url.rstrip("/")
    token = task_object.get("user_access_token")
    r = requests.post(
        base + "/am/connectors/oauth/microsoft/token",
        json={"refresh_token": refresh_token},
        cookies={"frontend_token": token}, timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError("Could not refresh Microsoft token: " + str(r.status_code) + " " + r.text[:160])
    return r.json().get("access_token")


def _split_ref(ref):
    """Picked items are "driveId:itemId" pairs (Graph addresses items by both)."""
    drive_id, _, item_id = ref.partition(":")
    return drive_id, item_id or drive_id


def _list_folder(gh, drive_id, folder_id):
    """All non-deleted children directly under a folder (paginated via @odata.nextLink)."""
    items = []
    url = _GRAPH + "/drives/" + drive_id + "/items/" + folder_id + "/children"
    params = {"$select": "id,name,file,folder,parentReference", "$top": 200}
    while url:
        resp = requests.get(url, params=params, headers=gh, timeout=30)
        params = None  # only needed on the first request; nextLink carries its own query
        if resp.status_code != 200:
            log_error("task", "run", "list_failed", str(resp.status_code) + " " + resp.text[:160])
            break
        data = resp.json()
        items.extend([i for i in (data.get("value") or []) if not i.get("deleted")])
        url = data.get("@odata.nextLink")
    return items


def _get_item(gh, drive_id, item_id):
    """Metadata for a single picked file or folder, or None if it can't be read."""
    resp = requests.get(
        _GRAPH + "/drives/" + drive_id + "/items/" + item_id,
        params={"$select": "id,name,file,folder,parentReference"},
        headers=gh, timeout=30,
    )
    if resp.status_code != 200:
        log_error("task", "run", "get_item_failed", str(resp.status_code) + " " + resp.text[:160])
        return None
    return resp.json()


def _extract_text(gh, drive_id, item):
    """Return the file's plain text, or '' if unsupported / undecodable."""
    item_id = item.get("id")
    mime = ((item.get("file") or {}).get("mimeType")) or ""
    base_url = _GRAPH + "/drives/" + drive_id + "/items/" + item_id + "/content"
    try:
        if mime in _OFFICE_MIMES:
            r = requests.get(base_url, params={"format": "pdf"}, headers=gh, timeout=60)
            if r.status_code != 200:
                return ""
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(r.content))
            return "\\n\\n".join((p.extract_text() or "") for p in reader.pages)
        if mime == "application/pdf":
            r = requests.get(base_url, headers=gh, timeout=60)
            if r.status_code != 200:
                return ""
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(r.content))
            return "\\n\\n".join((p.extract_text() or "") for p in reader.pages)
        if mime in _TEXT_MIMES:
            r = requests.get(base_url, headers=gh, timeout=60)
            return r.content.decode("utf-8", "replace") if r.status_code == 200 else ""
    except Exception as e:
        log_error("task", "run", "extract_failed", str(item.get("name")) + ": " + str(e))
    return ""


def initialize(least_action_task_object):
    conn = _conn(least_action_task_object)
    if not _auth_blob(conn).get("refresh_token"):
        raise RuntimeError("OneDrive connection is not authorized (missing microsoft_auth / refresh token)")
    if not conn.get("_am_team"):
        raise RuntimeError("OneDrive connection is missing the target team (_am_team)")
    if not (conn.get("item_ids") or "").strip():
        raise RuntimeError("OneDrive connection has no item_ids to import")
    log_info("task", "initialize", "ready", "OneDrive connector ready")
    return {"connection": conn}


def run(least_action_task_object, client):
    conn = (client or {}).get("connection") or _conn(least_action_task_object)
    token = least_action_task_object.get("user_access_token")
    team = conn.get("_am_team")
    connection_laui = least_action_task_object.get("connection_laui")
    if not token or not team or not connection_laui:
        log_error("task", "run", "bad_context", "missing user_access_token / _am_team / connection_laui")
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "missing token, team, or connection_laui"}}

    refs = [x for x in (conn.get("item_ids") or "").replace(",", " ").split() if x]
    kb_name = (conn.get("kb_name") or "").strip() or "OneDrive KB"
    base = AMConfig().api_client_base_url.rstrip("/")

    try:
        access_token = _access_token(conn, least_action_task_object)
    except Exception as e:
        log_error("task", "run", "microsoft_auth_failed", str(e))
        return {"execution_type": "sync", "status": "failed", "result": {"error": str(e)}}
    gh = {"Authorization": "Bearer " + str(access_token)}

    # each picked item may be a file (extract it directly) or a folder (walk it, recursing
    # into subfolders), bounded by _MAX_FILES
    seen = set()
    queue = [_split_ref(r) for r in refs]
    documents = []
    skipped = 0
    while queue and len(documents) < _MAX_FILES:
        drive_id, item_id = queue.pop(0)
        key = drive_id + ":" + item_id
        if key in seen:
            continue
        seen.add(key)
        item = _get_item(gh, drive_id, item_id)
        if not item:
            skipped += 1
            continue
        if item.get("folder"):
            for f in _list_folder(gh, drive_id, item_id):
                if len(documents) >= _MAX_FILES:
                    break
                if f.get("folder"):
                    queue.append((drive_id, f.get("id")))
                    continue
                text = _extract_text(gh, drive_id, f)
                if text and text.strip():
                    documents.append({"key": f.get("name") or f.get("id"), "text": text})
                else:
                    skipped += 1
        else:
            text = _extract_text(gh, drive_id, item)
            if text and text.strip():
                documents.append({"key": item.get("name") or item.get("id"), "text": text})
            else:
                skipped += 1

    if not documents:
        log_info("task", "run", "empty", "no importable documents found under the selected files/folders")
        return {"execution_type": "sync", "status": "success",
                "result": {"status": "ok", "documents": 0, "skipped": skipped}}

    coll = "onedrive_" + hashlib.sha1(str(connection_laui).encode("utf-8")).hexdigest()[:12]
    try:
        rr = requests.post(
            base + "/am/wiki/ingest",
            json={"name": kb_name, "documents": documents, "connection_laui": str(connection_laui),
                  "collection_name": coll, "team_laui": str(team), "recreate": True,
                  "tags": conn.get("_am_tags") or [], "source": "onedrive"},
            cookies={"frontend_token": token}, timeout=600,
        )
    except Exception as e:
        log_error("task", "run", "ingest_failed", str(e))
        return {"execution_type": "sync", "status": "failed", "result": {"error": "ingest failed: " + str(e)}}
    if not rr.ok:
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "ingest HTTP " + str(rr.status_code) + ": " + rr.text[:200]}}

    out = rr.json() if rr.content else {}
    if out.get("error"):
        return {"execution_type": "sync", "status": "failed", "result": {"error": out["error"]}}
    log_info("task", "run", "done",
             "documents=" + str(len(documents)) + " chunks=" + str(out.get("chunk_count"))
             + " wiki=" + str(out.get("wiki_laui")))
    return {"execution_type": "sync", "status": "success",
            "result": {"status": "ok", "documents": len(documents), "skipped": skipped,
                       "chunk_count": out.get("chunk_count"), "wiki_laui": out.get("wiki_laui"),
                       "collection_name": out.get("collection_name")}}


def check_completion(least_action_task_object, client, run_details):
    return {
        "status": run_details.get("status", "success"),
        "message": "OneDrive sync complete",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    out = completion_details.get("output", {}) or {}
    log_info("task", "finish", "summary",
             "documents=" + str(out.get("documents")) + " chunks=" + str(out.get("chunk_count")))
'''}

bashblock = {"main.sh": """#!/bin/bash
set -e
pip install pypdf>=4.0.0
echo "OneDriveToLeastActionKnowledge: installed pypdf (requests + embedding backend ship with the platform)."
"""}

# The `connection` template doubles as the connector form spec. `microsoft_auth` is an
# OAuth field (rendered as a "Connect with Microsoft" button). `item_ids` is a
# `onedrive_picker` field, rendered by the OneDrive File Picker v8 iframe (see
# frontend/src/components/am/OneDriveFilePickerButton.tsx). Qdrant is intentionally NOT a
# form field: the ingest path defaults to the bundled instance, same as the Drive connector.
# `_am_team` is injected into the saved content on connect.
connection = {
    "_connector": {"display_name": "OneDrive", "target": "knowledge", "default_cron": "0 */6 * * *"},
    "microsoft_auth": {
        "label": "Microsoft account", "type": "oauth", "provider": "microsoft", "required": True,
        # Files.ReadWrite (not just .Read) so this connection's consent always covers what
        # POST /connectors/oauth/microsoft/token's shared refresh scope requests (see
        # oauth_providers.PROVIDERS["microsoft"].refresh_scope) — every microsoft-provider
        # connection mints refreshes through that one endpoint, regardless of what each
        # connector's own consent requested, so under-scoping here would make refreshes
        # fail even though this connector itself only ever reads.
        "scopes": ["Files.ReadWrite", "Sites.Read.All"],
        "help": "Connect the Microsoft 365 account whose OneDrive/SharePoint files you want to "
                "import as a knowledge base.",
    },
    "item_ids": {
        "label": "OneDrive files or folders", "type": "onedrive_picker", "required": True,
        "auth_field": "microsoft_auth",
        "help": "Pick one or more OneDrive files and/or folders to import (folders are imported recursively).",
    },
    "kb_name": {
        "label": "Knowledge base name", "type": "text", "required": False,
        "default": "OneDrive KB",
        "help": "The name of the doc_wiki knowledge card this sync creates/updates.",
    },
}

payload = {}

prompt = (
    "Create a fully synchronous, self-contained operator that imports OneDrive files and/or folders into "
    "a Qdrant knowledge base. Auth is Microsoft OAuth: the connection holds a refresh token under "
    "microsoft_auth (a JSON blob); mint a live Graph access token by POSTing it to "
    "/am/connectors/oauth/microsoft/token. In run(): for each picked item_ids entry (a 'driveId:itemId' "
    "pair — Graph addresses items by both), fetch its metadata — if it's a folder, walk it recursively "
    "(bounded); if it's a file, extract it directly. Extract text from each file — Word/Excel/PowerPoint "
    "via the content?format=pdf conversion then pypdf, PDFs via pypdf directly, and plain "
    "text/markdown/csv via a raw content download — and POST the documents to /am/wiki/ingest with the "
    "connection_laui, a stable collection_name derived from the connection, team_laui from the "
    "connection's _am_team, and recreate=true so a re-sync rebuilds the collection cleanly. Never raise "
    "from run() except on missing context; return a sync status with the document + chunk counts and the "
    "created wiki laui."
)

description = """
Imports selected OneDrive files and/or folders (Word, Excel, PowerPoint, PDFs, and plain
text/markdown/csv; folders are imported recursively) into a Qdrant knowledge base and creates/updates a
doc_wiki knowledge card that agents can chat with via search_wiki. Auth is Microsoft OAuth — the
connection stores only a refresh token; a live access token is minted via the AM token endpoint so the
client secret never reaches the worker. Extracts text per file type and feeds the AM /wiki/ingest
endpoint (chunk + embed + card creation), rebuilding the collection each run so re-syncs stay idempotent.
Bound to a connection.OneDrive + a cron by the "Connect a tool" wizard; the operator's connection template
defines that form.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "OneDrive",
    "category": "Connectors",
    "tags": ["onedrive", "microsoft", "sharepoint", "knowledge", "rag", "qdrant", "embeddings", "connector", "sync", "oauth"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
