# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Jira write-back — move an issue across its workflow (a SYNC action → dict | false).

Reads creds from the connection (site/email/api_token) and issue_key + transition
(a transition name like "Done" or a numeric id) from action_variables. Resolves the
name against GET /issue/{key}/transitions, then POSTs to the same endpoint. Optional
comment is attached with the transition.
"""
codeblock = {"main.py": '''
import json

import requests

from src.common.logger.logger import log_error, log_info


def _site(conn):
    s = (conn.get("site") or "").strip().rstrip("/")
    if s and not s.startswith("http"):
        s = "https://" + s
    return s


def _adf(text):
    return {"type": "doc", "version": 1,
            "content": [{"type": "paragraph",
                         "content": [{"type": "text", "text": str(text)}]}]}


def _resolve_transition_id(site, auth, issue_key, transition):
    t = str(transition).strip()
    if t.isdigit():
        return t, None
    try:
        resp = requests.get(
            site + "/rest/api/3/issue/" + str(issue_key) + "/transitions",
            auth=auth, headers={"Accept": "application/json"}, timeout=20,
        )
    except Exception as e:
        return None, "transitions_fetch_failed: " + str(e)
    if resp.status_code != 200:
        return None, str(resp.status_code) + " " + resp.text[:200]
    available = (resp.json() or {}).get("transitions", [])
    for tr in available:
        if str(tr.get("name", "")).lower() == t.lower():
            return str(tr.get("id")), None
    names = ", ".join(str(tr.get("name")) for tr in available)
    return None, "no transition named '" + t + "' (available: " + names + ")"


def run(least_action_action_object, **kwargs):
    issue_key = kwargs.get("issue_key")
    transition = kwargs.get("transition")
    comment = kwargs.get("comment")
    resolution = kwargs.get("resolution")

    connection = least_action_action_object.get("connection", {}) or {}
    if isinstance(connection, str):
        connection = json.loads(connection)
    site = _site(connection)
    email = connection.get("email")
    api_token = connection.get("api_token")
    if not (site and email and api_token and issue_key and transition):
        log_error("action", "run", "missing_input", "need site/email/api_token + issue_key + transition")
        return False
    auth = (email, api_token)

    tid, err = _resolve_transition_id(site, auth, issue_key, transition)
    if not tid:
        log_error("action", "run", "transition_unresolved", str(err))
        return False

    body = {"transition": {"id": tid}}
    if comment:
        body["update"] = {"comment": [{"add": {"body": _adf(comment)}}]}
    if resolution:
        body["fields"] = {"resolution": {"name": str(resolution)}}

    try:
        resp = requests.post(
            site + "/rest/api/3/issue/" + str(issue_key) + "/transitions",
            json=body, auth=auth,
            headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=20,
        )
    except Exception as e:
        log_error("action", "run", "jira_request_failed", str(e))
        return False
    if resp.status_code in (200, 204):
        log_info("action", "run", "transitioned",
                 str(issue_key) + " -> " + str(transition)
                 + " (" + site + "/browse/" + str(issue_key) + ")")
        return True
    log_error("action", "run", "jira_error", str(resp.status_code) + " " + resp.text[:200])
    return False
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"JiraTransitionIssue: no extra dependencies.\"\n"}

action_variables = {
    "issue_key": "",
    "transition": "Done",
    "comment": None,
    "resolution": None,
}

# Sample creds (resolved from a connection.jira at run time; this is documentation only).
connection = {
    "site": "yourco.atlassian.net",
    "email": "",
    "api_token": "",
}

prompt = (
    "Create a synchronous action that moves a Jira issue across its workflow and returns a dict. Read "
    "site/email/api_token from the connection and issue_key + transition (a transition name like 'Done' or a "
    "numeric id) plus optional comment/resolution from action_variables. If transition is non-numeric, GET "
    "/rest/api/3/issue/{key}/transitions and match the name case-insensitively to its id; POST {transition:{id}} "
    "(plus update.comment / fields.resolution when given) to the same endpoint; on 200/204 return "
    "{ok, key, transition, url} else False. No async, no threading; never raise — return False on any error."
)

description = """
Transitions a Jira issue to a new workflow status (a synchronous write-back action). Reads the Jira creds from
the connection and issue_key + transition (name or id) from action_variables, resolving a status name to its
transition id automatically. Optionally attaches a comment/resolution. Returns {key, transition, url} or False.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Jira",
    "category": "Connectors",
    "tags": ["jira", "transition", "status", "workflow", "write-back", "action"],
}
