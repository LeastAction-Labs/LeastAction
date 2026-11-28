# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Gmail → LeastAction request cards (the scheduled puller behind the Gmail connector).

The Gmail analog of JiraToLeastActionRequests: it searches Gmail with a user-written
Gmail search query (the JQL analog), flattens each message to text, and POSTs each to
the am/wiki/request endpoint (which centralizes Requests-folder routing, idempotency on
the message id, and tags). Auth is Google OAuth: the connection holds only a refresh
token (as a JSON blob under `google_auth`); the operator mints a live access token via
the AM `/connectors/oauth/google/token` endpoint so the client secret never reaches the
worker. The connector wizard binds this operator to a `connection.gmail` + a cron; the
cron-worker runs it on schedule and "Sync now" runs it ad-hoc.
"""
operator_type = "Gmail"

codeblock = {"main.py": '''
import base64
import json

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info

_DEFAULT_QUERY = "is:unread newer_than:7d"
_GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"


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
    """Mint a fresh Google access token from the stored refresh token via the AM
    endpoint (which adds the install client secret). The worker authorizes with its
    user_access_token cookie, the same identity used for the card writes."""
    refresh_token = _auth_blob(conn).get("refresh_token")
    if not refresh_token:
        raise RuntimeError("Gmail connection is missing its Google refresh token")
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


def _header(headers, name):
    for h in headers or []:
        if (h.get("name") or "").lower() == name.lower():
            return h.get("value") or ""
    return ""


def _decode(data):
    if not data:
        return ""
    try:
        # Gmail body data is base64url and frequently arrives without padding.
        padded = data + ("=" * (-len(data) % 4))
        return base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8", "replace")
    except Exception:
        return ""


def _plain_body(payload):
    """Walk the MIME tree and return the first text/plain part (fallback: text/html)."""
    if not payload:
        return ""
    mime = payload.get("mimeType") or ""
    body = payload.get("body") or {}
    if mime == "text/plain" and body.get("data"):
        return _decode(body["data"])
    text_html = ""
    for part in payload.get("parts") or []:
        got = _plain_body(part)
        if got and (part.get("mimeType") == "text/plain"):
            return got
        if got and not text_html:
            text_html = got
    if not text_html and mime.startswith("text/") and body.get("data"):
        text_html = _decode(body["data"])
    return text_html


def _html_body(payload):
    """Walk the MIME tree and return the first text/html part (the rich body, if any)."""
    if not payload:
        return ""
    mime = payload.get("mimeType") or ""
    body = payload.get("body") or {}
    if mime == "text/html" and body.get("data"):
        return _decode(body["data"])
    for part in payload.get("parts") or []:
        got = _html_body(part)
        if got:
            return got
    return ""


def initialize(least_action_task_object):
    conn = _conn(least_action_task_object)
    if not _auth_blob(conn).get("refresh_token"):
        raise RuntimeError("Gmail connection is not authorized (missing google_auth / refresh token)")
    log_info("task", "initialize", "ready", "Gmail connector ready")
    return {"connection": conn}


def run(least_action_task_object, client):
    conn = (client or {}).get("connection") or _conn(least_action_task_object)
    token = least_action_task_object.get("user_access_token")
    team = str(least_action_task_object.get("team_laui"))
    if not token or not team:
        log_error("task", "run", "bad_context", "missing user_access_token or _am_team")
        return {"execution_type": "sync", "status": "failed", "result": {"error": "missing token or team"}}

    task_payload = least_action_task_object.get("payload",{})
    query = (task_payload.get("query") or "").strip() or _DEFAULT_QUERY
    doc_wiki_tags = task_payload.get("_am_tags",[])
    base = AMConfig().api_client_base_url.rstrip("/")
    user = requests.get(base + "/user/me", cookies={"frontend_token": token}).json()
    user_laui = user.get("laui")

    try:
        access_token = _access_token(conn, least_action_task_object)
    except Exception as e:
        log_error("task", "run", "google_auth_failed", str(e))
        return {"execution_type": "sync", "status": "failed", "result": {"error": str(e)}}
    gh = {"Authorization": "Bearer " + str(access_token)}

    try:
        listing = requests.get(
            _GMAIL + "/messages",
            params={"q": query, "maxResults": 25}, headers=gh, timeout=30,
        )
    except Exception as e:
        log_error("task", "run", "gmail_request_failed", str(e))
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "Gmail request failed: " + str(e)}}
    if listing.status_code != 200:
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "Gmail HTTP " + str(listing.status_code) + ": " + listing.text[:200]}}

    messages = listing.json().get("messages", []) or []
    created = 0
    skipped = 0
    created_lauis = []
    for m in messages:
        mid = m.get("id")
        if not mid:
            continue
        try:
            full = requests.get(_GMAIL + "/messages/" + mid, params={"format": "full"},
                                headers=gh, timeout=30)
            if full.status_code != 200:
                log_error("task", "run", "message_fetch_failed",
                          str(full.status_code) + " " + full.text[:120])
                continue
            msg = full.json()
            payload = msg.get("payload") or {}
            headers = payload.get("headers") or []
            subject = _header(headers, "Subject") or "(no subject)"
            sender = _header(headers, "From")
            to = _header(headers, "To")
            cc = _header(headers, "Cc")
            date = _header(headers, "Date")
            thread_laui = msg.get("threadId") or ""
            body = _plain_body(payload) or msg.get("snippet") or ""
            html = _html_body(payload)
            # a small machine-readable header so the agent + reply action can target
            # the right Gmail thread without re-fetching.
            reply_ctx = ("Reply context — thread_laui: " + thread_laui + " | message_id: " + mid
                         + " | from: " + sender + " | subject: " + subject + "\\n\\n")
            labels = [str(x).lower() for x in (msg.get("labelIds") or [])
                      if x not in ("UNREAD", "INBOX")][:5]
            # user tags chosen in the Connect dialog apply to every synced card, on
            # top of the message's own Gmail labels
            user_tags = [str(x).strip() for x in doc_wiki_tags if str(x).strip()]
            card_tags = list(dict.fromkeys(user_tags + labels))
            rr = requests.post(
                base + "/am/wiki/request",
                json={
                      "team_laui": team, "source": "gmail", "source_ref": mid,
                      "name": ((sender + ": " if sender else "") + subject)[:240],
                      "summary": (reply_ctx + body)[:20000], "tags": card_tags,
                      # structured fields for the rich email view (additive; agent
                      # flow still reads the reply context out of `summary`).
                      "body": html[:500000],
                      "email_subject": subject[:240],
                      "email_from": sender[:240], "email_to": to[:500],
                      "email_cc": cc[:500], "email_date": date[:120],
                      "inherit": False,
                      "access_patch": {"add": {"owners": {f"U{user_laui}": ""}}}
                },
                cookies={"frontend_token": token}, timeout=20,
            )
            if rr.ok:
                d = rr.json()
                if d.get("created"):
                    created += 1
                    if d.get("wiki_laui"):
                        created_lauis.append(str(d.get("wiki_laui")))
                elif d.get("status") == "exists":
                    skipped += 1
            else:
                log_error("task", "run", "request_failed", str(rr.status_code) + " " + rr.text[:160])
        except Exception as e:
            log_error("task", "run", "message_post_failed", str(e))

    log_info("task", "run", "done",
             "total=" + str(len(messages)) + " created=" + str(created) + " skipped=" + str(skipped))
    # created_lauis lets a post_action (LeastActionInvokeAgent) act on exactly the cards
    # this run created, without re-scanning the Requests folder.
    return {"execution_type": "sync", "status": "success",
            "result": {"status": "ok", "total": len(messages), "created": created,
                       "skipped": skipped, "created_lauis": created_lauis}}


def check_completion(least_action_task_object, client, run_details):
    return {
        "status": run_details.get("status", "success"),
        "message": "Gmail sync complete",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    out = completion_details.get("output", {}) or {}
    log_info("task", "finish", "summary",
             "created=" + str(out.get("created")) + " skipped=" + str(out.get("skipped")))
'''}

bashblock = {"main.sh": """#!/bin/bash
set -e
echo "GmailToLeastActionRequests: no extra dependencies (requests ships with the backend)."
"""}

# The `connection` template doubles as the connector form spec. `google_auth` is an
# OAuth field — the AM wizard renders a "Connect with Google" button for it (see
# connectors/registry.py) and stores the returned tokens here as a JSON blob. `_am_team`
# is injected into the saved content on connect.
connection = {
    "_connector": {"display_name": "Gmail", "target": "requests", "default_cron": "0 * * * *"},
    "google_auth": {
        "label": "Google account", "type": "oauth", "provider": "google", "required": True,
        "scopes": [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/gmail.compose",
        ],
        "help": "Connect the Gmail account whose messages you want to pull in and reply from.",
        "destination": "connection"
    },
    "query": {
        "label": "Which emails? (Gmail search)", "type": "text", "required": False,
        "placeholder": "is:unread newer_than:7d",
        "default": "is:unread newer_than:7d",
        "help": "Gmail search syntax, e.g. from:acme.com is:unread — the JQL analog.",
        "help_url": "https://support.google.com/mail/answer/7190",
        "destination": "payload"
    },
    "type": "individual"
}

payload = {}

prompt = (
    "Create a fully synchronous, self-contained operator that pulls Gmail messages (by a Gmail search "
    "query from the connection) into a team Inbox as request cards, idempotently. Auth is Google OAuth: "
    "the connection holds a refresh token under google_auth (a JSON blob); mint a live access token by "
    "POSTing the refresh_token to /am/connectors/oauth/google/token (authorized by the worker's "
    "user_access_token cookie). In run(): list messages via gmail/v1/users/me/messages?q=<query>, fetch "
    "each full message, extract subject/from/thread id and flatten the MIME tree to plain text, and POST "
    "each to am/wiki/request with source=gmail and source_ref=<message id> (idempotency key). Prepend a "
    "small machine-readable reply-context header (thread id, message id, from, subject) to the summary so "
    "a reply action can target the thread. No async, no threading; never raise from run() except on missing "
    "context; return a sync status with created/skipped counts."
)

description = """
Pulls Gmail messages (by a Gmail search query from the connection) into a team's Inbox as request cards,
idempotent on the message id. Fully self-contained + synchronous: searches Gmail, flattens each message to
text, and POSTs each to the am/wiki/request endpoint (which centralizes Requests-folder routing, idempotency
and tags). Auth is Google OAuth — the connection stores only a refresh token; a live access token is minted
via the AM token endpoint so the client secret never reaches the worker. Bound to a connection.gmail + a cron
by the "Connect a tool" wizard; the operator's connection template also defines that wizard's form.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Gmail",
    "category": "Connectors",
    "tags": ["gmail", "google", "email", "requests", "inbox", "connector", "sync", "oauth"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
