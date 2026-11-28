# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""GitHub → LeastAction request cards (the scheduled puller behind the GitHub connector).

Mirrors the Jira/Slack connectors: a thin, self-contained, synchronous operator that
lists a repo's open **issues and pull requests** and POSTs each to the ``am/wiki/request``
endpoint (which centralizes Requests-folder routing, idempotency on ``source_ref`` and
tags). The connector wizard ("Connect a tool") creates a ``connection.github`` + a cron
sync task bound to this operator; "Sync now" runs it ad-hoc.

This operator only **fetches** — it lists the repo's issues/PRs into the Inbox as request
cards; it never opens pull requests. Auth is a GitHub Personal Access Token resolved from the
seeded GithubToken connection at connect time (not entered in the wizard); the target team
(``_am_team``) and the worker's ``user_access_token`` authorize the card writes.
"""
operator_type = "Github"

codeblock = {"main.py": '''
import json

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info

_API = "https://api.github.com"


def _conn(task_object):
    c = task_object.get("connection", {}) or {}
    if isinstance(c, str):
        c = json.loads(c)
    return c


def _headers(conn):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + (conn.get("token") or ""),
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _repo(conn):
    owner = (conn.get("owner") or "").strip()
    repo = (conn.get("repo") or "").strip()
    # allow "owner/repo" pasted into either field
    if "/" in owner and not repo:
        owner, repo = owner.split("/", 1)
    return owner.strip("/"), repo.strip("/")


def initialize(least_action_task_object):
    conn = _conn(least_action_task_object)
    owner, repo = _repo(conn)
    if not (conn.get("token") and owner and repo):
        raise RuntimeError("connection failed. PAT not found.")
    if not conn.get("_am_team"):
        raise RuntimeError("GitHub connection is missing the target team (_am_team)")
    log_info("task", "initialize", "ready", "GitHub connector ready for " + owner + "/" + repo)
    return {"connection": conn}


def _diff_excerpt(files, per_file=800, total=9000):
    """Bounded unified-diff excerpts so a reader (the PM agent) can see what actually changed."""
    out, used = [], 0
    for f in files or []:
        chunk = ("--- " + str(f.get("filename")) + " (" + str(f.get("status")) + ", +"
                 + str(f.get("additions", 0)) + " -" + str(f.get("deletions", 0)) + ")\\n"
                 + (f.get("patch") or "(no text diff)")[:per_file])
        if used + len(chunk) > total:
            out.append("... more files omitted")
            break
        out.append(chunk)
        used += len(chunk)
    return "\\n".join(out)


def _pr_card(pr, files):
    """(extra_tags, summary) for one pull request: author, state, branch, size, changed files."""
    user = ((pr.get("user") or {}).get("login") or "unknown")
    state = "merged" if pr.get("merged") else (pr.get("state") or "open")
    head = pr.get("head") or {}
    base = pr.get("base") or {}
    names = [f.get("filename") for f in (files or []) if f.get("filename")]
    lines = [
        "PR by " + user + " (" + state + ") — " + str(head.get("ref")) + " -> " + str(base.get("ref")),
        str(pr.get("changed_files", len(names))) + " files, +" + str(pr.get("additions", 0))
        + " -" + str(pr.get("deletions", 0)) + ", " + str(pr.get("commits", 0)) + " commits."
        + " Head " + str(head.get("sha") or "")[:7] + ", updated " + str(pr.get("updated_at")),
        "Files: " + ", ".join(names[:30]) + (" …" if len(names) > 30 else ""),
        "",
        pr.get("body") or pr.get("title") or "",
        "",
        "Changes:",
        _diff_excerpt(files),
    ]
    return ["author-" + user.lower(), "state-" + state], "\\n".join(lines)


def _post_request(base, token, team, source_ref, name, summary, tags, source_url):
    try:
        rr = requests.post(
            base + "/am/wiki/request",
            json={"team_laui": team, "source": "github", "source_ref": source_ref,
                  "name": name[:240], "summary": summary, "tags": tags[:5],
                  "source_url": source_url},
            cookies={"frontend_token": token}, timeout=20,
        )
        if rr.ok:
            d = rr.json()
            if d.get("created"):
                return "created"
            if d.get("status") == "exists":
                return "skipped"
        else:
            log_error("task", "run", "request_failed", str(rr.status_code) + " " + rr.text[:160])
    except Exception as e:
        log_error("task", "run", "request_post_failed", str(e))
    return "error"


def run(least_action_task_object, client):
    # Self-contained + synchronous: list open issues AND pull requests, then POST each to
    # am/wiki/request (idempotency, folder routing and tags live there). GitHub's issues
    # endpoint returns PRs too (they carry a "pull_request" key), so one call covers both;
    # we label each card issue vs pr so an agent can tell them apart later.
    conn = (client or {}).get("connection") or _conn(least_action_task_object)
    token = least_action_task_object.get("user_access_token")
    team = conn.get("_am_team")
    if not token or not team:
        log_error("task", "run", "bad_context", "missing user_access_token or _am_team")
        return {"execution_type": "sync", "status": "failed", "result": {"error": "missing token or team"}}

    owner, repo = _repo(conn)
    what = (conn.get("pull") or "both").strip().lower()  # issues | prs | both
    branch = (conn.get("branch") or "").strip()  # only PRs from/into this branch (blank = all)
    base = AMConfig().api_client_base_url.rstrip("/")

    try:
        resp = requests.get(
            _API + "/repos/" + owner + "/" + repo + "/issues",
            params={"state": "all", "per_page": 50, "sort": "updated", "direction": "desc"},
            headers=_headers(conn), timeout=30,
        )
    except Exception as e:
        log_error("task", "run", "github_request_failed", str(e))
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "GitHub request failed: " + str(e)}}
    if resp.status_code != 200:
        return {"execution_type": "sync", "status": "failed",
                "result": {"error": "GitHub HTTP " + str(resp.status_code) + ": " + resp.text[:200]}}

    items = resp.json() or []
    created = skipped = 0
    for it in items:
        is_pr = bool(it.get("pull_request"))
        kind = "pr" if is_pr else "issue"
        if what == "issues" and is_pr:
            continue
        if what == "prs" and not is_pr:
            continue
        number = it.get("number")
        title = it.get("title") or ("#" + str(number))
        body = it.get("body") or title
        labels = [str((l or {}).get("name") or "").lower() for l in (it.get("labels") or [])]
        extra = []
        source_ref = kind + "-" + str(number)  # stable per issue/PR → idempotent
        if is_pr:
            # A PR gets one card per head commit, so a push shows up as a new card the
            # post-sync agent rules can fire on (and the changelog of pushes stays in the Inbox).
            api = _API + "/repos/" + owner + "/" + repo + "/pulls/" + str(number)
            try:
                pr = requests.get(api, headers=_headers(conn), timeout=30).json()
                if branch and branch not in ((pr.get("head") or {}).get("ref"), (pr.get("base") or {}).get("ref")):
                    continue
                files = requests.get(api + "/files", params={"per_page": 100},
                                     headers=_headers(conn), timeout=30).json()
                extra, body = _pr_card(pr, files if isinstance(files, list) else [])
                source_ref += "-" + str((pr.get("head") or {}).get("sha") or "")[:7]
            except Exception as e:
                log_error("task", "run", "pr_detail_failed", str(e))
        elif it.get("state") == "closed":
            continue  # closed issues are noise; closed/merged PRs are history worth keeping
        tags = ([kind] + extra + [x for x in labels if x])
        name = "#" + str(number) + " " + title
        # The card keeps the raw issue/PR body as its summary; provenance (repo + a
        # link back to the exact issue/PR) travels as structured source_url so the UI
        # can render a clean "From <repo>" header instead of inlined markdown.
        repo_url = "https://github.com/" + owner + "/" + repo
        item_url = it.get("html_url") or (repo_url + "/issues/" + str(number))
        state = _post_request(base, token, team, source_ref, name, body, tags, item_url)
        if state == "created":
            created += 1
        elif state == "skipped":
            skipped += 1

    log_info("task", "run", "done",
             owner + "/" + repo + " total=" + str(len(items)) + " created=" + str(created) + " skipped=" + str(skipped))
    return {"execution_type": "sync", "status": "success",
            "result": {"status": "ok", "repo": owner + "/" + repo,
                       "total": len(items), "created": created, "skipped": skipped}}


def check_completion(least_action_task_object, client, run_details):
    return {
        "status": run_details.get("status", "success"),
        "message": "GitHub sync complete",
        "output": run_details.get("result", {}),
    }


def finish(least_action_task_object, client, completion_details, run_details):
    out = completion_details.get("output", {}) or {}
    log_info("task", "finish", "summary",
             "created=" + str(out.get("created")) + " skipped=" + str(out.get("skipped")))
'''}

bashblock = {"main.sh": """#!/bin/bash
set -e
echo "GithubToLeastActionRequests: no extra dependencies (requests ships with the backend)."
"""}

# The `connection` template doubles as the **connector form spec** — the AM "Connect a
# tool" wizard renders the friendly form from it (no AM hardcoding). `_connector` is
# connector metadata (not a form field); `_am_team` is injected on connect. A field with a
# ``type: "select"`` + ``options`` renders as a dropdown in the wizard.
connection = {
    "_connector": {"display_name": "GitHub", "target": "requests", "default_cron": "0 * * * *"},
    "owner": {"label": "Repository owner", "type": "text", "required": True,
              "placeholder": "octocat", "help": "The user or org that owns the repo (or paste owner/repo)."},
    "repo": {"label": "Repository name", "type": "text", "required": True, "placeholder": "hello-world"},
    "pull": {"label": "Pull which items?", "type": "select", "required": False, "default": "both",
             "options": ["issues", "prs", "both"],
             "help": "What to import into the team's Inbox as request cards."},
    "branch": {"label": "Only PRs on branch", "type": "text", "required": False, "placeholder": "release",
               "help": "Leave blank for every PR. Set a branch name to import only PRs raised from it or into it."},
}

payload = {}

prompt = (
    "Create a fully synchronous, self-contained operator that pulls a GitHub repo's open issues and "
    "pull requests (per the connection's owner/repo/token) into a team Inbox as request cards, "
    "idempotently. In run(): GET /repos/{owner}/{repo}/issues?state=open (which returns PRs too, "
    "flagged by a pull_request key), label each item issue vs pr, and POST each to the am/wiki/request "
    "endpoint (which centralizes Requests-folder routing, idempotency on source_ref and tags). The team "
    "to fill (_am_team) comes from the connection; the worker's user_access_token authorizes the writes. "
    "No async, no threading; never raise from run() except on missing context; return a sync status with "
    "created/skipped counts."
)

description = """
Pulls a GitHub repo's open issues and pull requests (per the connection) into a team's Inbox as request
cards, idempotent on the issue/PR number. Fully self-contained + synchronous: lists items via the GitHub
REST API and POSTs each to the am/wiki/request endpoint (Requests-folder routing, idempotency and tags).
Bound to a connection.github + a cron schedule by the "Connect a tool" wizard; the operator's connection
template also defines that wizard's form.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "GitHub",
    "category": "Connectors",
    "tags": ["github", "issues", "pull-requests", "requests", "inbox", "connector", "sync"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
