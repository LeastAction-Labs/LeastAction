# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Jira write-back — assign (or unassign) an issue (a SYNC action → dict | false).

Reads creds from the connection (site/email/api_token) and issue_key from
action_variables, plus one of account_id / email / unassign. Jira Cloud assigns by
accountId, so an email is resolved through /rest/api/3/user/search first. PUTs to
/rest/api/3/issue/{key}/assignee.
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


def _resolve_account_id(site, auth, email):
    try:
        resp = requests.get(
            site + "/rest/api/3/user/search", params={"query": str(email)},
            auth=auth, headers={"Accept": "application/json"}, timeout=20,
        )
    except Exception as e:
        return None, "user_search_failed: " + str(e)
    if resp.status_code != 200:
        return None, str(resp.status_code) + " " + resp.text[:200]
    users = resp.json() or []
    for u in users:
        if str(u.get("emailAddress", "")).lower() == str(email).lower():
            return u.get("accountId"), None
    if users:
        return users[0].get("accountId"), None
    return None, "no user matching '" + str(email) + "'"


def run(least_action_action_object, **kwargs):
    issue_key = kwargs.get("issue_key")
    account_id = kwargs.get("account_id")
    assignee_email = kwargs.get("email")
    unassign = bool(kwargs.get("unassign"))

    connection = least_action_action_object.get("connection", {}) or {}
    if isinstance(connection, str):
        connection = json.loads(connection)
    site = _site(connection)
    email = connection.get("email")
    api_token = connection.get("api_token")
    if not (site and email and api_token and issue_key):
        log_error("action", "run", "missing_input", "need site/email/api_token + issue_key")
        return False
    auth = (email, api_token)

    if unassign:
        account_id = None
    elif not account_id:
        if not assignee_email:
            log_error("action", "run", "missing_input", "need account_id, email, or unassign=true")
            return False
        account_id, err = _resolve_account_id(site, auth, assignee_email)
        if not account_id:
            log_error("action", "run", "assignee_unresolved", str(err))
            return False

    try:
        resp = requests.put(
            site + "/rest/api/3/issue/" + str(issue_key) + "/assignee",
            json={"accountId": account_id}, auth=auth,
            headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=20,
        )
    except Exception as e:
        log_error("action", "run", "jira_request_failed", str(e))
        return False
    if resp.status_code in (200, 204):
        who = "unassigned" if account_id is None else str(account_id)
        log_info("action", "run", "assigned",
                 str(issue_key) + " -> " + who + " (" + site + "/browse/" + str(issue_key) + ")")
        return True
    log_error("action", "run", "jira_error", str(resp.status_code) + " " + resp.text[:200])
    return False
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"JiraAssignIssue: no extra dependencies.\"\n"}

action_variables = {
    "issue_key": "",
    "account_id": None,
    "email": None,
    "unassign": False,
}

# Sample creds (resolved from a connection.jira at run time; this is documentation only).
connection = {
    "site": "yourco.atlassian.net",
    "email": "",
    "api_token": "",
}

prompt = (
    "Create a synchronous action that assigns (or unassigns) a Jira issue and returns a dict. Read "
    "site/email/api_token from the connection and issue_key from action_variables, plus one of account_id, "
    "email, or unassign=true. Jira Cloud assigns by accountId: when only an email is given, GET "
    "/rest/api/3/user/search?query=email and match emailAddress to its accountId; when unassign is true send "
    "accountId null. PUT {accountId} to /rest/api/3/issue/{key}/assignee; on 200/204 return {ok, key, assignee, "
    "url} else False. No async, no threading; never raise — return False on any error."
)

description = """
Assigns or unassigns a Jira issue (a synchronous write-back action). Reads the Jira creds from the connection
and issue_key from action_variables, taking an account_id directly, resolving an email to its accountId, or
unassigning when unassign=true. Returns {key, assignee, url} or False.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Jira",
    "category": "Connectors",
    "tags": ["jira", "assign", "assignee", "write-back", "action"],
}
