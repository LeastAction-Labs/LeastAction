# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Jira → LeastAction request cards (the scheduled puller behind the Jira connector).

A thin operator: it reuses the AM connector logic (`jira_test` / `jira_sync`) which
already does the Jira search, ADF→text, and the idempotent `create_request` write —
so there is no duplicated request-shaping logic. The connector wizard creates a task
bound to this operator + a `connection.jira`; the cron-worker runs it on schedule and
"Sync now" runs it ad-hoc. Auth + the team to fill come from the connection content
(`_am_team`); the worker's `user_access_token` authorizes the card writes.
"""
operator_type = "Jira"

codeblock = {"main.py": '''
import json

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info

_DEFAULT_JQL = "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC"


def _conn(task_object):
    c = task_object.get("connection", {}) or {}
    if isinstance(c, str):
        c = json.loads(c)
    return c


def _site(conn):
    s = (conn.get("site") or "").strip().rstrip("/")
    if s and not s.startswith("http"):
        s = "https://" + s
    return s


def _adf_to_text(node):
    """Flatten Jira's Atlassian Document Format (rich description) to plain text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    out = []
    if isinstance(node, dict):
        if node.get("type") == "text" and node.get("text"):
            out.append(node["text"])
        for ch in node.get("content") or []:
            out.append(_adf_to_text(ch))
    elif isinstance(node, list):
        for ch in node:
            out.append(_adf_to_text(ch))
    return " ".join(x for x in out if x).strip()


def initialize(least_action_task_object):
    conn = _conn(least_action_task_object)
    if not (conn.get("site") and conn.get("email") and conn.get("api_token")):
        raise RuntimeError("Jira connection is missing site / email / api_token")
    if not conn.get("_am_team"):
        raise RuntimeError("Jira connection is missing the target team (_am_team)")
    log_info("task", "initialize", "ready", "Jira connector ready")
    return {"connection": conn}


def run(least_action_task_object, client):
    # Fully synchronous + self-contained: search Jira, then POST each issue to the
    # am/wiki/request endpoint (the HTTP form of create_request — idempotency, folder
    # routing and tags live there). No async, no per-tool AM helper.
    conn = (client or {}).get("connection") or _conn(least_action_task_object)
    token = least_action_task_object.get("user_access_token")
    team = conn.get("_am_team")
    if not token or not team:
        log_error("task", "run", "bad_context", "missing user_access_token or _am_team")
        return {"execution_type": "sync", "status": "failed", "result": {"error": "missing token or team"}}

    site = _site(conn)
    email = conn.get("email")
    api_token = conn.get("api_token")
    jql = (conn.get("jql") or "").strip() or _DEFAULT_JQL
    base = AMConfig().api_client_base_url.rstrip("/")

    try:
        resp = requests.get(
            site + "/rest/api/3/search/jql",
            params={"jql": jql, "maxResults": 50,
                    "fields": "summary,description,project,labels,status"},
            auth=(email, api_token), headers={"Accept": "application/json"}, timeout=30,
        )
    except Exception as e:
        log_error("task", "run", "jira_request_failed", str(e))
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "Jira request failed: " + str(e)}}
    if resp.status_code != 200:
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "Jira HTTP " + str(resp.status_code) + ": " + resp.text[:200]}}

    issues = resp.json().get("issues", []) or []
    # Fail loud on the "silent anonymous" case. An expired / revoked Jira API token is
    # NOT rejected by /search/jql — Jira serves an empty issue list to unauthenticated
    # callers, so a dead credential looks exactly like a healthy "0 results" sync. When
    # we get zero issues, confirm the credential actually authenticates: /myself needs a
    # real user and 401s for a bad token. Only then do we know 0 means "no matches".
    if not issues:
        try:
            me = requests.get(site + "/rest/api/3/myself", auth=(email, api_token),
                              headers={"Accept": "application/json"}, timeout=15)
        except Exception as e:
            log_error("task", "run", "jira_auth_check_failed", str(e))
            return {"execution_type": "sync", "status": "failed",
                    "result": {"error": "Jira auth check failed: " + str(e)}}
        if me.status_code != 200:
            log_error("task", "run", "jira_auth_rejected",
                      "HTTP " + str(me.status_code) + " on /myself")
            return {"execution_type": "sync", "status": "failed",
                    "result": {"error": ("Jira credentials rejected (HTTP " + str(me.status_code)
                                          + " on /myself) - the API token is likely expired or "
                                          "revoked. Regenerate it at id.atlassian.com and update "
                                          "the connection's api_token.")}}
        log_info("task", "run", "no_issues",
                 "authenticated as " + str((me.json() or {}).get("emailAddress") or "?")
                 + " but the JQL returned 0 issues - check the JQL / project access")
    created = 0
    skipped = 0
    for it in issues:
        key = it.get("key") or ""
        f = it.get("fields") or {}
        summary = f.get("summary") or key
        desc = _adf_to_text(f.get("description")) or summary
        proj = ((f.get("project") or {}).get("key") or "").lower()
        tags = [t for t in ([proj] if proj else []) + [str(x).lower() for x in (f.get("labels") or [])]][:5]
        try:
            rr = requests.post(
                base + "/am/wiki/request",
                json={"team_laui": team, "source": "jira", "source_ref": key,
                      "name": (key + ": " + summary)[:240], "summary": desc, "tags": tags},
                cookies={"frontend_token": token}, timeout=20,
            )
            if rr.ok:
                d = rr.json()
                if d.get("created"):
                    created += 1
                elif d.get("status") == "exists":
                    skipped += 1
            else:
                log_error("task", "run", "request_failed", str(rr.status_code) + " " + rr.text[:160])
        except Exception as e:
            log_error("task", "run", "request_post_failed", str(e))

    log_info("task", "run", "done",
             "total=" + str(len(issues)) + " created=" + str(created) + " skipped=" + str(skipped))
    return {"execution_type": "sync", "status": "success",
            "result": {"status": "ok", "total": len(issues), "created": created, "skipped": skipped}}


def check_completion(least_action_task_object, client, run_details):
    return {
        "status": run_details.get("status", "success"),
        "message": "Jira sync complete",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    out = completion_details.get("output", {}) or {}
    log_info("task", "finish", "summary",
             "created=" + str(out.get("created")) + " skipped=" + str(out.get("skipped")))
'''}

bashblock = {"main.sh": """#!/bin/bash
set -e
echo "JiraToLeastActionRequests: no extra dependencies (httpx ships with the backend)."
"""}

# The `connection` template doubles as the **connector form spec** — the AM wizard
# renders the friendly form from it (no AM hardcoding). At runtime the operator reads
# the *saved* connection's content (flat strings), not this template, so the rich shape
# here is harmless. `_connector` is connector metadata (not a form field); `_am_team` is
# injected into the saved content on connect.
connection = {
    "_connector": {"display_name": "Jira", "target": "requests", "default_cron": "0 * * * *"},
    "site": {"label": "Site URL", "type": "url", "required": True,
             "placeholder": "yourco.atlassian.net", "help": "Your Atlassian site, e.g. yourco.atlassian.net"},
    "email": {"label": "Account email", "type": "text", "required": True, "placeholder": "you@company.com"},
    "api_token": {"label": "API token", "type": "password", "required": True,
                  "help": "Create one at id.atlassian.com → Security → API tokens",
                  "help_url": "https://id.atlassian.com/manage-profile/security/api-tokens"},
    "jql": {"label": "Which issues? (JQL)", "type": "text", "required": False,
            "default": "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC"},
}

payload = {}

prompt = (
    "Create a fully synchronous, self-contained operator that pulls Jira issues (by a JQL from the "
    "connection) into a team Inbox as request cards, idempotently. In run(): search Jira via "
    "/rest/api/3/search/jql (basic auth: site/email/api_token from the connection), flatten each issue's "
    "ADF description to text, and POST each issue to the am/wiki/request endpoint — which centralizes "
    "Requests-folder routing, idempotency (on source_ref) and tags. The team to fill (_am_team) and the "
    "JQL come from the connection; the worker's user_access_token authorizes the writes. No async, no "
    "threading; never raise from run() except on missing context; return a sync status with created/skipped counts."
)

description = """
Pulls Jira issues (by JQL from the connection) into a team's Inbox as request cards, idempotent on the
issue key. Fully self-contained + synchronous: searches Jira and POSTs each issue to the am/wiki/request
endpoint (which centralizes Requests-folder routing, idempotency and tags). Bound to a connection.jira +
a cron schedule by the "Connect a tool" wizard; the operator's connection template also defines that wizard's form.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Jira",
    "category": "Connectors",
    "tags": ["jira", "requests", "inbox", "connector", "sync"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
