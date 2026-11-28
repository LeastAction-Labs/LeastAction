# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Slack write-back — post a message to a channel (a SYNC action → true/false).

The push counterpart to the SlackToLeastActionRequests pull task. Reads the bot token
from the connection and `channel` + `text` from action_variables; POSTs to chat.postMessage.
"""
codeblock = {"main.py": '''
import json

import requests

from src.common.logger.logger import log_error, log_info


def run(least_action_action_object, **kwargs):
    # The executor calls run(action_object, **action_variables) -> read inputs from kwargs.
    text = kwargs.get("text")
    connection = least_action_action_object.get("connection", {}) or {}
    if isinstance(connection, str):
        connection = json.loads(connection)
    bot = connection.get("bot_token")
    # Channel: use a caller-provided value only if it looks like a Slack ID (C/G/D…);
    # otherwise fall back to the connection's configured channel_id. (Callers often
    # don't know the Slack channel; the connection does.)
    channel = str(kwargs.get("channel") or "").strip()
    if not channel or channel[:1] not in ("C", "G", "D"):
        channel = connection.get("channel_id") or channel
    if not (bot and channel and text):
        log_error("action", "run", "missing_input", "need bot_token + channel + text")
        return False
    body = {"channel": str(channel), "text": str(text)}
    if kwargs.get("thread_ts"):  # reply inside that thread
        body["thread_ts"] = str(kwargs["thread_ts"])
    try:
        resp = requests.post(
            "https://slack.com/api/chat.postMessage",
            json=body,
            headers={"Authorization": "Bearer " + str(bot), "Content-Type": "application/json; charset=utf-8"},
            timeout=20,
        )
    except Exception as e:
        log_error("action", "run", "slack_request_failed", str(e))
        return False
    data = resp.json() if resp.content else {}
    if data.get("ok"):
        log_info("action", "run", "posted", "Posted message to " + str(channel))
        return True
    log_error("action", "run", "slack_error", str(data.get("error") or resp.status_code))
    return False
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"SlackPostMessage: no extra dependencies.\"\n"}

action_variables = {"channel": "", "text": "", "thread_ts": ""}

# Sample creds (resolved from a connection.slack at run time; documentation only).
connection = {
    "bot_token": "",
}

prompt = (
    "Create a synchronous action that posts a message to a Slack channel and returns true/false. Read the "
    "bot_token from the connection and channel + text from action_variables; POST to chat.postMessage with "
    "a Bearer token; return True when the response ok is true else False. No async, no threading; never raise."
)

description = """
Posts a message to a Slack channel (a synchronous write-back action → true/false). Reads the bot token from
the connection and channel + text from action_variables. The push counterpart to the Slack pull task.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "Slack",
    "category": "Connectors",
    "tags": ["slack", "post", "write-back", "action"],
}
