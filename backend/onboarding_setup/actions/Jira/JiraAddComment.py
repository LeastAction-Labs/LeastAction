# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Jira write-back — add a comment to a Jira issue (a SYNC action → true/false).

The counterpart to the JiraToLeastActionRequests pull *task*: this is the push side.
Reads creds from the connection (site/email/api_token) and `issue_key` + `comment`
from action_variables; POSTs an ADF comment to /rest/api/3/issue/{key}/comment.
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


def run(least_action_action_object, **kwargs):
    # The executor calls run(action_object, **action_variables), so read inputs from kwargs.
    issue_key = kwargs.get("issue_key")
    comment = kwargs.get("comment")
    connection = least_action_action_object.get("connection", {}) or {}
    if isinstance(connection, str):
        connection = json.loads(connection)
    site = _site(connection)
    email = connection.get("email")
    api_token = connection.get("api_token")
    if not (site and email and api_token and issue_key and comment):
        log_error("action", "run", "missing_input", "need site/email/api_token + issue_key + comment")
        return False
    adf = {"type": "doc", "version": 1,
           "content": [{"type": "paragraph", "content": [{"type": "text", "text": str(comment)}]}]}
    try:
        resp = requests.post(
            site + "/rest/api/3/issue/" + str(issue_key) + "/comment",
            json={"body": adf}, auth=(email, api_token),
            headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=20,
        )
    except Exception as e:
        log_error("action", "run", "jira_request_failed", str(e))
        return False
    if resp.status_code in (200, 201):
        log_info("action", "run", "commented", "Added comment to " + str(issue_key))
        return True
    log_error("action", "run", "jira_error", str(resp.status_code) + " " + resp.text[:200])
    return False
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"JiraAddComment: no extra dependencies.\"\n"}

action_variables = {"issue_key": "", "comment": ""}

# Sample creds (resolved from a connection.jira at run time; this is documentation only).
connection = {
    "site": "yourco.atlassian.net",
    "email": "",
    "api_token": "",
}

prompt = (
    "Create a synchronous action that adds a comment to a Jira issue and returns true/false. Read "
    "site/email/api_token from the connection and issue_key + comment from action_variables; POST an ADF "
    "comment to /rest/api/3/issue/{issue_key}/comment with basic auth; return True on 200/201 else False. "
    "No async, no threading; never raise — return False on any error."
)

description = """
Adds a comment to a Jira issue (a synchronous write-back action → true/false). Reads the Jira creds from
the connection and issue_key + comment from action_variables. The push counterpart to the Jira pull task.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Jira",
    "category": "Connectors",
    "tags": ["jira", "comment", "write-back", "action"],
}
