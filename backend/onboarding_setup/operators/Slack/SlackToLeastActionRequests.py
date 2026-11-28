# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Slack → LeastAction request cards (the scheduled puller behind the Slack connector).

Fully synchronous + self-contained (mirrors the Jira operator): reads a channel's recent
messages via conversations.history and POSTs each to the am/wiki/request endpoint (which
centralizes Requests-folder routing, idempotency on source_ref, and tags). No AM code —
this is just an operator whose `connection` template drives the wizard form.
"""
operator_type = "Slack"

codeblock = {"main.py": '''
import json
import time

import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info


def _conn(task_object):
    c = task_object.get("connection", {}) or {}
    if isinstance(c, str):
        c = json.loads(c)
    return c


_LOOKBACK = 3600  # ponytail: mentions older than 1h are ignored (a sync gap longer than that drops them)


def _slack_get(bot, method, params):
    r = requests.get("https://slack.com/api/" + method, params=params,
                     headers={"Authorization": "Bearer " + str(bot)}, timeout=30)
    return r.json() if r.content else {}


def _human(m):
    # skip joins / edits / system messages and every bot post (incl. our own replies -> no loop)
    return not m.get("bot_id") and m.get("subtype") in (None, "thread_broadcast")


def _mention_cards(bot, channel, messages, conn_laui=""):
    """Messages that @mention the bot (top-level or in a thread) from the last _LOOKBACK
    seconds, each with the thread above it, so a question about an earlier post (e.g. the
    agent's own summary) carries that post as context."""
    auth = _slack_get(bot, "auth.test", {})
    uid = auth.get("user_id")
    if not uid:
        raise RuntimeError("Slack auth.test failed: " + str(auth.get("error")))
    tag = "<@" + uid + ">"
    since = time.time() - _LOOKBACK

    def asks(m):
        return _human(m) and tag in (m.get("text") or "") and float(m.get("ts") or 0) > since

    def card(m, before):
        ts = str(m.get("ts") or "")
        q = (m.get("text") or "").replace(tag, "").strip()
        m["_question"] = q
        lines = ["Slack message addressed to you (@" + str(auth.get("user") or "agent") + ").",
                 "channel: " + str(channel), "ts: " + ts, "thread_ts: " + str(m.get("thread_ts") or ts),
                 "from: <@" + str(m.get("user") or "") + ">", "connection_laui: " + str(conn_laui),
                 "", "Question: " + q]
        if before:
            lines += ["", "Thread so far (oldest first):"]
            for x in before[-10:]:
                who = "you (the agent)" if (x.get("bot_id") or x.get("user") == uid) else "<@" + str(x.get("user")) + ">"
                lines.append("- " + who + ": " + (x.get("text") or "")[:3000])
        return (m, "\\n".join(lines), ["slack", "mention"])

    out = []
    for m in messages:
        if m.get("reply_count") and float(m.get("latest_reply") or 0) > since:
            thread = _slack_get(bot, "conversations.replies",
                                {"channel": channel, "ts": m.get("ts"), "limit": 200}).get("messages") or []
            out += [card(r, thread[:i]) for i, r in enumerate(thread) if i and asks(r)]
        if asks(m):
            out.append(card(m, []))
    return out


def initialize(least_action_task_object):
    conn = _conn(least_action_task_object)
    if not (conn.get("bot_token") and conn.get("channel_id")):
        raise RuntimeError("Slack connection is missing bot_token / channel_id")
    if not conn.get("_am_team"):
        raise RuntimeError("Slack connection is missing the target team (_am_team)")
    log_info("task", "initialize", "ready", "Slack connector ready")
    return {"connection": conn}


def run(least_action_task_object, client):
    conn = (client or {}).get("connection") or _conn(least_action_task_object)
    token = least_action_task_object.get("user_access_token")
    team = conn.get("_am_team")
    if not token or not team:
        log_error("task", "run", "bad_context", "missing user_access_token or _am_team")
        return {"execution_type": "sync", "status": "failed", "result": {"error": "missing token or team"}}

    bot = conn.get("bot_token")
    channel = conn.get("channel_id")
    base = AMConfig().api_client_base_url.rstrip("/")

    try:
        resp = requests.get(
            "https://slack.com/api/conversations.history",
            params={"channel": channel, "limit": 50},
            headers={"Authorization": "Bearer " + str(bot)}, timeout=30,
        )
    except Exception as e:
        log_error("task", "run", "slack_request_failed", str(e))
        return {"execution_type": "sync", "status": "failed", "result": {"error": "Slack request failed: " + str(e)}}
    data = resp.json() if resp.content else {}
    if not data.get("ok"):
        err = data.get("error") or ("HTTP " + str(resp.status_code))
        return {"execution_type": "sync", "status": "failed", "result": {"error": "Slack error: " + str(err)}}

    messages = data.get("messages", []) or []
    if str(conn.get("pull") or "all") == "mentions":
        try:
            cards = _mention_cards(bot, channel, messages, conn.get("_am_connection") or "")
        except Exception as e:
            log_error("task", "run", "slack_mentions_failed", str(e))
            return {"execution_type": "sync", "status": "failed", "result": {"error": str(e)}}
    else:
        cards = [(m, (m.get("text") or "").strip(), ["slack"]) for m in messages if _human(m)]
    created = 0
    skipped = 0
    created_lauis = []
    for m, text, tags in cards:
        if not text:
            continue
        ts = m.get("ts") or ""
        name = (m.get("_question") or text).split("\\n")[0][:120]
        try:
            rr = requests.post(
                base + "/am/wiki/request",
                json={"team_laui": team, "source": "slack", "source_ref": str(channel) + ":" + str(ts),
                      "name": name, "summary": text, "tags": tags},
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
            log_error("task", "run", "request_post_failed", str(e))

    log_info("task", "run", "done",
             "total=" + str(len(messages)) + " created=" + str(created) + " skipped=" + str(skipped))
    # created_lauis lets a post_action (LeastActionInvokeAgent) act on exactly the cards
    # this run created, without re-scanning the Requests folder.
    return {"execution_type": "sync", "status": "success",
            "result": {"status": "ok", "total": len(messages), "created": created,
                       "skipped": skipped, "created_lauis": created_lauis}}


def check_completion(least_action_task_object, client, run_details):
    return {"status": run_details.get("status", "success"),
            "message": "Slack sync complete", "output": run_details.get("result", {})}


def finish(least_action_task_object, client, completion_details, run_details):
    out = completion_details.get("output", {}) or {}
    log_info("task", "finish", "summary",
             "created=" + str(out.get("created")) + " skipped=" + str(out.get("skipped")))
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"SlackToLeastActionRequests: no extra dependencies.\"\n"}

# The `connection` template doubles as the wizard form spec (see the Jira operator).
connection = {
    "_connector": {"display_name": "Slack", "target": "requests", "default_cron": "*/5 * * * *"},
    "bot_token": {"label": "Bot token", "type": "password", "required": True,
                  "placeholder": "xoxb-...",
                  "help": "Slack app → OAuth & Permissions → Bot User OAuth Token (needs channels:history)",
                  "help_url": "https://api.slack.com/apps"},
    "channel_id": {"label": "Channel ID", "type": "text", "required": True,
                   "placeholder": "C0123456789",
                   "help": "The channel to watch — open the channel → View channel details → the ID (C…) at the bottom"},
    "pull": {"label": "Pull which messages?", "type": "select", "required": False, "default": "all",
             "options": ["all", "mentions"],
             "help": "all: every top-level message. mentions: only messages that @mention the bot "
                     "(threads too, with the thread as context) — for an agent you chat with in Slack. "
                     "Mentions also need the bot to be in the channel."},
}

payload = {}

prompt = (
    "Create a fully synchronous, self-contained operator that pulls recent Slack messages from a channel "
    "into a team Inbox as request cards, idempotently. In run(): GET conversations.history with the bot "
    "token (Bearer) for the channel_id from the connection, skip messages with a subtype or empty text, "
    "and POST each to the am/wiki/request endpoint (which centralizes folder routing, idempotency on "
    "source_ref = channel:ts, and tags). The team (_am_team) comes from the connection; the worker's "
    "user_access_token authorizes the writes. No async, no threading; never raise from run() except on "
    "missing context; return a sync status with created/skipped counts."
)

description = """
Pulls recent Slack channel messages into a team's Inbox as request cards, idempotent on channel:ts.
Fully self-contained + synchronous: reads conversations.history and POSTs each message to am/wiki/request
(which centralizes folder routing, idempotency and tags). Bound to a connection.slack + a cron schedule by
the "Connect a tool" wizard; the operator's connection template also defines that wizard's form.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Slack",
    "category": "Connectors",
    "tags": ["slack", "requests", "inbox", "connector", "sync"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}

verified = False

status = "draft"
