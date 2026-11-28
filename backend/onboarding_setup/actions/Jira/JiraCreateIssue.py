# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Jira write-back — create an issue/ticket (a SYNC action → issue dict | false).

The push counterpart to the JiraToLeastActionRequests pull task. Reads creds from the
connection (site/email/api_token) and project_key + summary (+ optional description,
issue_type, priority, labels, assignee, parent) from action_variables; POSTs to
/rest/api/3/issue and returns the created key/url so the agent can chain further calls.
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


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value).strip()]


def run(least_action_action_object, **kwargs):
    project_key = kwargs.get("project_key")
    summary = kwargs.get("summary")
    description = kwargs.get("description")
    issue_type = kwargs.get("issue_type") or "Task"
    priority = kwargs.get("priority")
    labels = _as_list(kwargs.get("labels"))
    assignee_account_id = kwargs.get("assignee_account_id")
    parent_key = kwargs.get("parent_key")
    extra_fields = kwargs.get("extra_fields") or {}

    connection = least_action_action_object.get("connection", {}) or {}
    if isinstance(connection, str):
        connection = json.loads(connection)
    site = _site(connection)
    email = connection.get("email")
    api_token = connection.get("api_token")
    if not (site and email and api_token and project_key and summary):
        log_error("action", "run", "missing_input", "need site/email/api_token + project_key + summary")
        return False

    fields = {
        "project": {"key": str(project_key)},
        "summary": str(summary),
        "issuetype": {"name": str(issue_type)},
    }
    if description:
        fields["description"] = _adf(description)
    if priority:
        fields["priority"] = {"name": str(priority)}
    if labels:
        fields["labels"] = labels
    if assignee_account_id:
        fields["assignee"] = {"accountId": str(assignee_account_id)}
    if parent_key:
        fields["parent"] = {"key": str(parent_key)}
    if isinstance(extra_fields, dict):
        fields.update(extra_fields)

    try:
        resp = requests.post(
            site + "/rest/api/3/issue",
            json={"fields": fields}, auth=(email, api_token),
            headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=20,
        )
    except Exception as e:
        log_error("action", "run", "jira_request_failed", str(e))
        return False
    if resp.status_code in (200, 201):
        data = resp.json() if resp.content else {}
        key = data.get("key")
        log_info("action", "run", "created",
                 "Created issue " + str(key) + " (" + site + "/browse/" + str(key) + ")")
        return True
    log_error("action", "run", "jira_error", str(resp.status_code) + " " + resp.text[:200])
    return False
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"JiraCreateIssue: no extra dependencies.\"\n"}

action_variables = {
    "project_key": "",
    "summary": "",
    "description": "",
    "issue_type": "Task",
    "priority": None,
    "labels": None,
    "assignee_account_id": None,
    "parent_key": None,
}

# Sample creds (resolved from a connection.jira at run time; this is documentation only).
connection = {
    "site": "yourco.atlassian.net",
    "email": "",
    "api_token": "",
}

prompt = (
    "Create a synchronous action that creates a Jira issue and returns the created issue. Read "
    "site/email/api_token from the connection and project_key + summary (required) plus optional "
    "description, issue_type (default Task), priority, labels, assignee_account_id, parent_key, "
    "extra_fields from action_variables; POST fields to /rest/api/3/issue with basic auth; on 200/201 "
    "return {ok, key, id, self, url} (url = site/browse/KEY) else False. For a subtask set "
    "issue_type='Sub-task' and parent_key. No async, no threading; never raise — return False on any error."
)

description = """
Creates a Jira issue/ticket (a synchronous write-back action). Reads the Jira creds from the connection and
project_key + summary (+ optional description, issue_type, priority, labels, assignee, parent) from
action_variables. Returns the created issue {key, url, ...} so the agent can chain a comment or transition.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Jira",
    "category": "Connectors",
    "tags": ["jira", "create", "issue", "ticket", "write-back", "action"],
}
