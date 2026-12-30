# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Approved groups: the chat groups an agent may post to without a person approving
each message, although its other external actions wait for approval.

The list is ``auto_approve_posts`` on the agent_task, edited by people in the tool
permissions dialog. A rule names one action, one connection and one channel id, and a
call has to match all three exactly. Anything else is queued as before, so a mistake in
a rule or a call costs an approval, never an unreviewed action.
"""

import re
from typing import Any

from pydantic import ValidationError

from src.core.am.celery.schema import AutoApprovePost
from src.common.logger.logger import log_error

# A message and where it goes. Any other variable could redirect the post (a webhook
# url, for one), so a call that carries one is not a plain post and needs approval.
_POST_VARIABLES = {"channel", "text", "thread_ts"}
_CALL_ARGS = {"action_laui", "connection_laui", "action_variables", "item_type"}

# A Slack channel id. Names are refused: SlackPostMessage sends a channel it does not
# recognise as an id to the connection's default channel, which may be another group.
_CHANNEL_ID = re.compile(r"^[CGD][A-Z0-9]{7,}$")

# The fields that decide what an agent may do without a person.
APPROVAL_FIELDS = {"automation_mode", "auto_approve_posts", "tool_allowlist"}


def auto_approve_rules(item: Any) -> list[AutoApprovePost]:
    """The usable rules on an agent_task. A malformed one is skipped (and logged): its
    posts then wait for approval."""
    rules = []
    for raw in getattr(item, "auto_approve_posts", None) or []:
        try:
            rule = AutoApprovePost.model_validate(raw)
        except ValidationError as e:
            log_error("am", "am.auto_approve", "invalid_rule", str(e))
            continue
        if _CHANNEL_ID.match(rule.channel):
            rules.append(rule)
        else:
            log_error("am", "am.auto_approve", "invalid_rule", f"not a channel id: {rule.channel}")
    return rules


def is_auto_approved(rules: list[AutoApprovePost], tool_name: str, args: dict) -> bool:
    if tool_name != "run_action" or not rules or set(args) - _CALL_ARGS:
        return False
    variables = args.get("action_variables")
    if not isinstance(variables, dict) or set(variables) - _POST_VARIABLES:
        return False
    called = (args.get("action_laui"), args.get("connection_laui"), variables.get("channel"))
    return any(called == (r.action_laui, r.connection_laui, r.channel) for r in rules)


def approved_groups_prompt(rules: list[AutoApprovePost]) -> str:
    """Tells the agent which groups it can post to directly, and exactly how."""
    if not rules:
        return ""
    groups = "\n".join(
        f"- {r.label or r.channel}: run_action(action_laui=\"{r.action_laui}\", "
        f"connection_laui=\"{r.connection_laui}\", "
        f"action_variables={{\"channel\": \"{r.channel}\", \"text\": <message>}})"
        for r in rules
    )
    return (
        "[Groups you may post to without approval]\n"
        "These posts are sent at once, with no review. Call them exactly as written (thread_ts "
        "may be added to reply in a thread). Every other action waits for a person's approval. "
        "When you queue one, you can post its review link here.\n" + groups
    )
