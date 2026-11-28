# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Google Drive → LeastAction knowledge base (the scheduled sync behind the Drive connector).

The Drive analog of the connectors: it reads the selected Drive files and/or folders (folders
are walked recursively), extracts text from each file (Google Docs → all tabs via the Docs
API; Word .docx → python-docx; PDFs → pypdf; plain text/markdown/csv → download), and POSTs
each file individually to the AM
`/wiki/ingest` endpoint — one `doc_wiki` card + one small Qdrant collection per file (named
after the file, same granularity as Gmail's one request card per message), so every synced
file shows up as its own browsable item under the team's Knowledge folder instead of one
opaque aggregate card. Auth is Google OAuth: the connection holds only a refresh token (JSON
blob under `google_auth`); the operator mints a live access token via the AM
`/connectors/oauth/google/token` endpoint so the client secret never reaches the worker.
`recreate=true` on each file's ingest rebuilds that file's collection cleanly so a re-sync
never accumulates duplicate vectors, and re-syncing a file with an unchanged name updates its
existing card in place rather than duplicating it.

This same connection can *also* back the team's document storage (the S3 replacement —
see `src/am/storage/resolve.py`) so a user only has to connect one "Google Drive" instead
of a second, confusingly-similar "Google Drive (Document Storage)" tool: the `purpose` field
below opts this connection in as the team's input and/or output store, keyed by the same
`google_auth` refresh token. The OAuth scope carries both `drive.readonly` (existing
recursive folder-listing behavior, unchanged) and `drive.file` (lets the storage layer create
files this app owns) so picking a purpose doesn't require re-scoping reads.
"""
operator_type = "Drive"

codeblock = {"main.py": '''
import hashlib
import io
import json

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info

_DRIVE = "https://www.googleapis.com/drive/v3"
_DOCS = "https://docs.googleapis.com/v1/documents"
_MAX_FILES = 200
_TEXT_MIMES = ("text/plain", "text/markdown", "text/csv", "application/json", "text/html")
_GOOGLE_DOC = "application/vnd.google-apps.document"
_GOOGLE_FOLDER = "application/vnd.google-apps.folder"
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_GOOGLE_SHEET = "application/vnd.google-apps.spreadsheet"
_GOOGLE_SLIDES = "application/vnd.google-apps.presentation"
# ponytail: a Sheet exports as CSV of its FIRST tab only; agents read every tab via gsheets__get_values.
_EXPORT_AS = {_GOOGLE_SHEET: "text/csv", _GOOGLE_SLIDES: "text/plain"}
_TYPE_TAGS = {_GOOGLE_DOC: "type-doc", _GOOGLE_SHEET: "type-sheet", _GOOGLE_SLIDES: "type-slides",
              "application/pdf": "type-pdf", _DOCX_MIME: "type-word"}


def _conn(task_object):
    c = task_object.get("connection", {}) or {}
    if isinstance(c, str):
        c = json.loads(c)
    return c


def _auth_blob(conn):
    auth = conn.get("google_auth")
    if isinstance(auth, str):
        auth = json.loads(auth or "{}")
    return auth or {}


def _access_token(conn, task_object):
    refresh_token = _auth_blob(conn).get("refresh_token")
    if not refresh_token:
        raise RuntimeError("Drive connection is missing its Google refresh token")
    base = AMConfig().api_client_base_url.rstrip("/")
    token = task_object.get("user_access_token")
    r = requests.post(
        base + "/am/connectors/oauth/google/token",
        json={"refresh_token": refresh_token},
        cookies={"frontend_token": token}, timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError("Could not refresh Google token: " + str(r.status_code) + " " + r.text[:160])
    return r.json().get("access_token")


def _list_folder(gh, folder_id):
    """All non-trashed files directly under a folder (paginated)."""
    files = []
    page_token = None
    while True:
        params = {
            "q": "'" + folder_id + "' in parents and trashed = false",
            "fields": "nextPageToken, files(id, name, mimeType, modifiedTime, shortcutDetails)",
            "pageSize": 200,
            "supportsAllDrives": "true", "includeItemsFromAllDrives": "true", "corpora": "allDrives",
        }
        if page_token:
            params["pageToken"] = page_token
        resp = requests.get(_DRIVE + "/files", params=params, headers=gh, timeout=30)
        if resp.status_code != 200:
            log_error("task", "run", "list_failed", folder_id + ": " + str(resp.status_code) + " " + resp.text[:160])
            _SKIPPED.append({"id": folder_id, "status": "list " + str(resp.status_code)})
            break
        data = resp.json()
        files.extend(_resolve(x) for x in (data.get("files", []) or []))
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return files


_SKIPPED = []  # [{id, name, status}] reported in the run output so a skip is never silent


def _resolve(f):
    """A Drive shortcut stands in for its target (a shared folder is often added as one)."""
    sd = f.get("shortcutDetails") or {}
    if sd.get("targetId"):
        return dict(f, id=sd["targetId"], mimeType=sd.get("targetMimeType") or f.get("mimeType"))
    return f


def _get_item(gh, item_id):
    """Metadata for a single picked file or folder, or None if it can't be read."""
    resp = requests.get(
        _DRIVE + "/files/" + item_id,
        params={"fields": "id, name, mimeType, modifiedTime, shortcutDetails", "supportsAllDrives": "true"},
        headers=gh, timeout=30,
    )
    if resp.status_code != 200:
        log_error("task", "run", "get_item_failed", item_id + ": " + str(resp.status_code) + " " + resp.text[:160])
        _SKIPPED.append({"id": item_id, "status": resp.status_code})
        return None
    return _resolve(resp.json())


def _content_text(content):
    out = []
    for el in content or []:
        para = el.get("paragraph")
        if para:
            out.append("".join(
                (e.get("textRun") or {}).get("content", "")
                for e in para.get("elements") or []
            ))
        table = el.get("table")
        if table:
            for row in table.get("tableRows") or []:
                for cell in row.get("tableCells") or []:
                    out.append(_content_text(cell.get("content")))
    return "".join(out)


def _flatten_tab_units(tabs):
    """Every tab (and nested child tab), depth-first, as its own (tab_id, title, text) unit
    — the Drive analog of Gmail's one-card-per-message: each Google Doc tab becomes its own
    card rather than being merged into one opaque document."""
    units = []
    for tab in tabs or []:
        props = tab.get("tabProperties") or {}
        text = _content_text(((tab.get("documentTab") or {}).get("body") or {}).get("content"))
        if text.strip():
            units.append((props.get("tabId") or "", props.get("title") or "", text))
        units.extend(_flatten_tab_units(tab.get("childTabs")))
    return units


def _extract_text(gh, f):
    """Return a non-Google-Doc file's plain text, or '' if unsupported / undecodable
    (Google Docs are handled per-tab in _extract_units)."""
    fid = f.get("id")
    mime = f.get("mimeType") or ""
    try:
        if mime in _EXPORT_AS:
            r = requests.get(_DRIVE + "/files/" + fid + "/export",
                             params={"mimeType": _EXPORT_AS[mime]}, headers=gh, timeout=60)
            return r.text if r.status_code == 200 else ""
        if mime == _DOCX_MIME:
            r = requests.get(_DRIVE + "/files/" + fid, params={"alt": "media", "supportsAllDrives": "true"},
                             headers=gh, timeout=60)
            if r.status_code != 200:
                return ""
            from docx import Document
            doc = Document(io.BytesIO(r.content))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells]
                    if any(cells):
                        parts.append("\\t".join(cells))
            return "\\n\\n".join(parts)
        if mime == "application/pdf":
            r = requests.get(_DRIVE + "/files/" + fid, params={"alt": "media", "supportsAllDrives": "true"},
                             headers=gh, timeout=60)
            if r.status_code != 200:
                return ""
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(r.content))
            return "\\n\\n".join((p.extract_text() or "") for p in reader.pages)
        if mime in _TEXT_MIMES:
            r = requests.get(_DRIVE + "/files/" + fid, params={"alt": "media", "supportsAllDrives": "true"},
                             headers=gh, timeout=60)
            return r.content.decode("utf-8", "replace") if r.status_code == 200 else ""
    except Exception as e:
        log_error("task", "run", "extract_failed", str(f.get("name")) + ": " + str(e))
    return ""


def _extract_units(gh, f):
    """Return [(unit_id, unit_name, text)] for a file: one unit per Google Doc tab (each tab
    is its own card), otherwise a single unit for the whole file. unit_id is the stable
    identity (source_ref + collection key); a single-tab doc keeps the bare file id so it
    stays idempotent with earlier syncs."""
    fid = f.get("id")
    name = f.get("name") or fid
    mime = f.get("mimeType") or ""
    try:
        if mime == _GOOGLE_DOC:
            r = requests.get(_DOCS + "/" + fid,
                             params={"includeTabsContent": "true"}, headers=gh, timeout=60)
            if r.status_code == 200:
                tab_units = _flatten_tab_units((r.json() or {}).get("tabs") or [])
                if len(tab_units) > 1:
                    return [(fid + ":" + (tid or str(i)),
                             name + " - " + (title or ("Tab " + str(i + 1))), text)
                            for i, (tid, title, text) in enumerate(tab_units)]
                if len(tab_units) == 1:
                    return [(fid, name, tab_units[0][2])]
            r = requests.get(_DRIVE + "/files/" + fid + "/export",
                             params={"mimeType": "text/plain"}, headers=gh, timeout=60)
            text = r.text if r.status_code == 200 else ""
            return [(fid, name, text)] if text.strip() else []
        text = _extract_text(gh, f)
        return [(fid, name, text)] if text and text.strip() else []
    except Exception as e:
        log_error("task", "run", "extract_failed", str(name) + ": " + str(e))
        return []


def _type_tag(mime):
    return _TYPE_TAGS.get(mime) or ("type-text" if mime in _TEXT_MIMES else "type-file")


def _slug(s):
    return "-".join(str(s or "").lower().split())


def _classify(prev_seen, fid, modified):
    """A file's event against the previous run's {file_id: modifiedTime}. No previous map
    means this run is the baseline: files are ingested but fire no agent rules."""
    if prev_seen is None:
        return "baseline"
    if fid not in prev_seen:
        return "new"
    return "unchanged" if prev_seen[fid] == modified else "changed"


def _prev_seen(base, token, task_laui):
    """The ``seen`` map the previous run returned (read off this task's last_run_output, the
    same place LeastActionInvokeAgent reads created_lauis), or None if there is none.
    ponytail: a failed run returns no map, so the run after it is a baseline again."""
    if not task_laui:
        return None
    try:
        r = requests.get(base + "/catalog/get", params={"item_laui": str(task_laui)},
                         cookies={"frontend_token": token}, timeout=30)
        lro = ((r.json() or {}).get("last_run_output") or {}) if r.status_code == 200 else {}
    except Exception as e:
        log_error("task", "run", "prev_seen_failed", str(e))
        return None
    result = ((lro.get("run_output") or {}).get("result")
              or (lro.get("completion_output") or {}).get("output") or {})
    seen = result.get("seen") if isinstance(result, dict) else None
    return seen if isinstance(seen, dict) else None


def initialize(least_action_task_object):
    conn = _conn(least_action_task_object)
    if not _auth_blob(conn).get("refresh_token"):
        raise RuntimeError("Drive connection is not authorized (missing google_auth / refresh token)")
    if not conn.get("_am_team"):
        raise RuntimeError("Drive connection is missing the target team (_am_team)")
    if not (conn.get("item_ids") or "").strip():
        raise RuntimeError("Drive connection has no item_ids to import")
    log_info("task", "initialize", "ready", "Drive connector ready")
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

    item_ids = [x for x in (conn.get("item_ids") or "").replace(",", " ").split() if x]
    base = AMConfig().api_client_base_url.rstrip("/")
    purpose = conn.get("purpose", "knowledge_only")

    try:
        access_token = _access_token(conn, least_action_task_object)
    except Exception as e:
        log_error("task", "run", "google_auth_failed", str(e))
        return {"execution_type": "sync", "status": "failed", "result": {"error": str(e)}}
    gh = {"Authorization": "Bearer " + str(access_token)}

    # each picked item may be a file (extract it directly) or a folder (walk it, recursing
    # into subfolders), bounded by _MAX_FILES
    # New / changed detection: files whose modifiedTime matches the previous run's are
    # skipped before extraction (no re-embed); the rest are tagged drive-new/drive-changed
    # and reported in created_lauis so post-sync agent rules fire on them only.
    prev_seen = _prev_seen(base, token, least_action_task_object.get("laui"))
    new_seen = {}
    counts = {"new": 0, "changed": 0, "unchanged": 0}

    del _SKIPPED[:]
    seen = set()
    queue = list(item_ids)
    units = []  # [(unit_id, unit_name, text, tags, event)] — one per Google Doc tab, else one per file
    skipped = 0

    def _take(f, folder_name):
        fid = f.get("id")
        modified = f.get("modifiedTime")
        event = _classify(prev_seen, fid, modified)
        if event == "unchanged":
            new_seen[fid] = modified
            counts["unchanged"] += 1
            return True
        file_units = _extract_units(gh, f)
        if not file_units:
            _SKIPPED.append({"id": fid, "name": f.get("name"), "status": "no extractable text"})
            return False
        new_seen[fid] = modified
        tags = [_type_tag(f.get("mimeType") or "")]
        if folder_name:
            tags.append("folder-" + _slug(folder_name))
        if event in counts:
            tags.append("drive-" + event)
            counts[event] += 1
        units.extend(u + (tags, event) for u in file_units)
        return True
    while queue and len(units) < _MAX_FILES:
        item_id = queue.pop(0)
        if item_id in seen:
            continue
        seen.add(item_id)
        item = _get_item(gh, item_id)
        if not item:
            skipped += 1
            continue
        if (item.get("mimeType") or "") == _GOOGLE_FOLDER:
            for f in _list_folder(gh, item_id):
                if len(units) >= _MAX_FILES:
                    break
                if (f.get("mimeType") or "") == _GOOGLE_FOLDER:
                    queue.append(f.get("id"))
                    continue
                if not _take(f, item.get("name")):
                    skipped += 1
        elif not _take(item, None):
            skipped += 1

    if not units:
        log_info("task", "run", "empty", "no importable documents found under the selected files/folders")
        return {"execution_type": "sync", "status": "success",
                "result": {"status": "ok", "documents": 0, "skipped": skipped,
                           "unchanged": counts["unchanged"], "created_lauis": [],
                           "skipped_items": list(_SKIPPED),
                           "seen": new_seen, "baseline": prev_seen is None}}

    # One doc_wiki card + one small Qdrant collection per file (idempotent: re-syncing the
    # same file name updates its existing card in place, the same catalog upsert-by-name
    # behavior every connector relies on — Gmail gets this via source_ref, Drive files
    # don't carry a stable id-based identity field on the card so the name is it).
    created = 0
    total_chunks = 0
    new_lauis = []
    changed_lauis = []
    conn_short = hashlib.sha1(str(connection_laui).encode("utf-8")).hexdigest()[:10]
    for unit_id, name, text, file_tags, event in units:
        coll = "gdrive_" + conn_short + "_" + hashlib.sha1(str(unit_id).encode("utf-8")).hexdigest()[:10]
        try:
            if purpose == "knowledge_only":
                rr = requests.post(
                    base + "/am/wiki/ingest",
                    json={"name": name, "documents": [{"key": name, "text": text}],
                          "connection_laui": str(connection_laui), "collection_name": coll,
                          "team_laui": str(team), "recreate": True, "tags": (conn.get("_am_tags") or []) + file_tags,
                          "source": "gdrive", "source_id": str(unit_id)},
                    cookies={"frontend_token": token}, timeout=600,
                )
            else:
                rr = requests.post(
                    base + "/am/wiki/request",
                    json={
                        "team_laui": team, "source": "gdrive", "source_ref": str(unit_id),
                        "name": name,
                        "tags": (conn.get("_am_tags") or []) + file_tags,
                        "body": text,
                    },
                    cookies={"frontend_token": token}, timeout=20,
                )
        except Exception as e:
            log_error("task", "run", "ingest_failed", name + ": " + str(e))
            skipped += 1
            continue
        if not rr.ok:
            log_error("task", "run", "ingest_failed", name + ": HTTP " + str(rr.status_code) + " " + rr.text[:160])
            skipped += 1
            continue
        out = rr.json() if rr.content else {}
        if out.get("error"):
            log_error("task", "run", "ingest_failed", name + ": " + str(out["error"]))
            skipped += 1
            continue
        created += 1
        total_chunks += out.get("chunk_count") or 0
        if out.get("wiki_laui") and event == "new":
            new_lauis.append(str(out.get("wiki_laui")))
        elif out.get("wiki_laui") and event == "changed":
            changed_lauis.append(str(out.get("wiki_laui")))

    log_info("task", "run", "done",
             "ingested=" + str(created) + " new=" + str(counts["new"]) + " changed="
             + str(counts["changed"]) + " skipped unchanged=" + str(counts["unchanged"])
             + " skipped=" + str(skipped) + " chunks=" + str(total_chunks)
             + (" (baseline: no agent rules fire)" if prev_seen is None else ""))
    return {"execution_type": "sync", "status": "success",
            "result": {"status": "ok", "documents": created, "skipped": skipped,
                       "unchanged": counts["unchanged"], "chunk_count": total_chunks,
                       # what post-sync agent rules act on (LeastActionInvokeAgent)
                       "created_lauis": new_lauis + changed_lauis,
                       "new_lauis": new_lauis, "changed_lauis": changed_lauis,
                       "new_names": [u[1] for u in units if u[4] == "new"],
                       "changed_names": [u[1] for u in units if u[4] == "changed"],
                       "skipped_items": list(_SKIPPED),
                       "seen": new_seen, "baseline": prev_seen is None}}


def check_completion(least_action_task_object, client, run_details):
    return {
        "status": run_details.get("status", "success"),
        "message": "Drive sync complete",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    out = completion_details.get("output", {}) or {}
    log_info("task", "finish", "summary",
             "documents=" + str(out.get("documents")) + " chunks=" + str(out.get("chunk_count")))
'''}

bashblock = {"main.sh": """#!/bin/bash
set -e
pip install pypdf>=4.0.0 python-docx>=1.1.2
echo "DriveToLeastActionKnowledge: installed pypdf + python-docx (requests + embedding backend ship with the platform)."
"""}

# The `connection` template doubles as the connector form spec. `google_auth` is an OAuth
# field (rendered as a "Connect with Google" button). Qdrant is intentionally NOT a form
# field: the ingest path (_qdrant) defaults to the bundled instance (host "qdrant", port
# 6333, no key), so the user only picks the account + folders. To target a managed Qdrant,
# add qdrant_host/qdrant_port/qdrant_api_key/qdrant_use_https to the saved connection JSON.
# `_am_team` is injected into the saved content on connect.
connection = {
    "_connector": {"display_name": "Google Drive", "target": "knowledge", "default_cron": "0 */6 * * *"},
    "google_auth": {
        "label": "Google account", "type": "oauth", "provider": "google", "required": True,
        "scopes": [
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/drive.file",
            # agent-time Google tools (engine/google_workspace.py): Sheets + Docs read/write
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/documents",
        ],
        "help": "Connect the Google account whose Drive folders you want to import as a knowledge base.",
    },
    "item_ids": {
        "label": "Drive files or folders", "type": "drive_picker", "required": True,
        "auth_field": "google_auth",
        "help": "Pick one or more Drive files and/or folders to import (folders are imported recursively).",
    },
    "purpose": {
        "label": "Also use for document storage", "type": "select", "required": False,
        "options": ["knowledge_only", "input", "output", "both"], "default": "knowledge_only",
        "help": "knowledge_only: just imports these files for search. input: also store uploaded "
                "source files/templates in this Drive account. output: also store generated/filled "
                "documents here. both: use this one Drive account for both. Replaces a separate "
                "S3/storage connector — no need for a second connection.",
    },
    "storage_folder_id": {
        "label": "Storage folder ID (optional)", "type": "text", "required": False,
        "help": "Where input/output documents get written when 'Also use for document storage' is "
                "set. Leave blank to store at the root of the connected account's Drive. Unused "
                "when left on knowledge_only.",
    },
}

payload = {}

prompt = (
    "Create a fully synchronous, self-contained operator that imports Google Drive files and/or folders into "
    "a Qdrant knowledge base, one doc_wiki card per file. Auth is Google OAuth: the connection holds a refresh "
    "token under google_auth (a JSON blob); mint a live access token by POSTing it to "
    "/am/connectors/oauth/google/token. In run(): for each picked item_ids entry, fetch its metadata — if it's "
    "a folder, walk it recursively (bounded); if it's a file, extract it directly. Extract text from each file "
    "— Google Docs via the Docs API with includeTabsContent=true so every tab (and nested child tab) is captured, "
    "Word .docx via python-docx, PDFs via pypdf, and plain text/markdown/csv via alt=media — then, for EACH file "
    "individually (not batched), POST it to /am/wiki/ingest with the file's own "
    "name, a collection_name derived from the connection + the Drive file id, team_laui from the connection's "
    "_am_team, and recreate=true so re-syncing that file rebuilds its collection cleanly without duplicating "
    "vectors, and updates its existing card in place (same name) rather than creating a new one. Never raise "
    "from run() except on missing context; return a sync status with the created/skipped counts and total chunks."
)

description = """
Imports selected Google Drive files and/or folders (Google Docs — all tabs, Word .docx, PDFs, plain
text/markdown/csv; folders imported recursively) into a Qdrant knowledge base, one doc_wiki card per file
(browsable under the team's Knowledge
folder, same granularity as Gmail's one card per message) that agents can chat with via search_wiki. Auth is
Google OAuth — the connection stores only a refresh token; a live access token is minted via the AM token
endpoint so the client secret never reaches the worker. Rebuilds each file's collection on every run so re-syncs
stay idempotent. Bound to a connection.drive + a cron by the "Connect a tool" wizard. The connection's "purpose"
field can also opt this account in as the team's input/output document storage (src/am/storage/resolve.py), so
one Google Drive connection covers both knowledge import and storage.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Google Drive",
    "category": "Connectors",
    "tags": ["drive", "google", "knowledge", "rag", "qdrant", "embeddings", "connector", "sync", "oauth"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
