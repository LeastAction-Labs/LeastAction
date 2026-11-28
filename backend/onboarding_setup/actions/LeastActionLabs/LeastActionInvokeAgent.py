# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""LeastAction Invoke Agent — the post-sync agent router (a SYNC post_action → true/false).

Attached to a connector's sync task as a ``post_actions`` entry by the Connect-a-tool
wizard. After every sync it looks at the request cards created *this run*, matches each
card's text against the user-defined subtext conditions (first match wins), groups the
matches per condition's agent, and invokes that agent on them — exactly like selecting an
inbox card and clicking Execute (same ``run_agent_task`` + ``update_wiki`` writeback, so
each card transitions ``new → in_progress`` with a ``thread_laui`` + ``assigned_agent_laui``).

Two invocation modes (chosen in the form, passed as ``mode``):
  * ``per_email``  — one agent thread per matching card (mirrors individual chat exactly).
  * ``batched``    — all cards matching a condition go into ONE thread (aggregated prompt),
                     and every card in the group is stamped with that shared thread.

Auth: the action calls the internal API with the executor's ``user_access_token`` (the same
``frontend_token`` cookie the connector's operator uses), so it acts as the connecting user.
Reads ``team_laui``, ``source``, ``conditions`` ([{subtext, agent_laui}]), ``mode`` from
action_variables. Never raises — returns True on completion, False only on a hard failure.
"""
codeblock = {"main.py": '''
import requests

from src.core.am.config import AMConfig
from src.common.logger.logger import log_error, log_info


def _base():
    return AMConfig().api_client_base_url.rstrip("/")


def _get(base, token, path, params):
    try:
        r = requests.get(base + path, params=params, cookies={"frontend_token": token}, timeout=30)
        if r.status_code != 200:
            log_error("action", "invoke_agent", "http_get",
                      path + " -> " + str(r.status_code) + " " + r.text[:160])
            return None
        return r.json()
    except Exception as e:
        log_error("action", "invoke_agent", "http_get_error", path + ": " + str(e))
        return None


def _post(base, token, path, body):
    try:
        r = requests.post(base + path, json=body, cookies={"frontend_token": token}, timeout=60)
        if r.status_code not in (200, 201):
            log_error("action", "invoke_agent", "http_post",
                      path + " -> " + str(r.status_code) + " " + r.text[:160])
            return None
        return r.json()
    except Exception as e:
        log_error("action", "invoke_agent", "http_post_error", path + ": " + str(e))
        return None


def _get_item(base, token, laui):
    return _get(base, token, "/catalog/get", {"item_laui": str(laui)})


def _find_requests_folder(base, token, team_laui):
    """The <team>/Requests folder (folder.ai) that create_request writes cards into."""
    data = _get(base, token, "/catalog/get", {
        "item_laui": str(team_laui), "parent_or_child": "child",
        "item_type": "folder.ai", "per_page": 200, "page": 1, "item_permission": "view",
    }) or {}
    for it in data.get("items", []) or []:
        f = it.get("item", it) if isinstance(it, dict) else it
        if (f.get("name") or "") == "Requests":
            return str(f.get("laui"))
    return None


def _fallback_new_cards(base, token, team_laui, source):
    """Cards not yet acted on (status=new) for this source — used when the operator
    didn't report created_lauis (older sync tasks)."""
    rf = _find_requests_folder(base, token, team_laui)
    if not rf:
        return []
    data = _get(base, token, "/catalog/get", {
        "item_laui": rf, "parent_or_child": "child", "item_type": "doc_wiki",
        "per_page": 100, "page": 1, "item_permission": "view",
        "sort_by": "created_at", "sort_order": "desc",
    }) or {}
    out = []
    for it in data.get("items", []) or []:
        card = it.get("item", it) if isinstance(it, dict) else it
        if (card.get("status") == "new") and (not source or (card.get("source") or "") == source):
            out.append(str(card.get("laui")))
    return out


def _synced_card_lauis(base, token, task_laui, team_laui, source, run_session=None):
    """The cards created by THIS sync run: prefer the operator's reported created_lauis
    (fresh off the task's last_run_output). If the key is present we trust it verbatim —
    even an empty list means 'this run created nothing', so we must NOT fall back and
    re-pick already-processed cards (which would double-invoke on an overlapping run).
    Only fall back to the new+source scan for legacy tasks that don't report the key.
    Post-actions run even when the sync failed, and the row may already hold another
    run's output (overlapping run, or this run's write failed): route nothing then."""
    if task_laui:
        t = _get_item(base, token, task_laui) or {}
        if run_session and str(t.get("last_run_session_id") or "") != str(run_session):
            log_info("action", "invoke_agent", "stale_output", "task row holds another run's output")
            return []
        lro = t.get("last_run_output") or {}
        if not lro.get("run_output"):
            return []  # the sync failed / was cancelled: nothing was synced
        result = ((lro.get("run_output") or {}).get("result")
                  or (lro.get("completion_output") or {}).get("output") or {})
        if isinstance(result, dict) and "created_lauis" in result:
            return [str(x) for x in (result.get("created_lauis") or [])]
    return _fallback_new_cards(base, token, team_laui, source)


def _matches(needle, hay):
    """``*`` matches every card; ``a + b`` needs every part (AND); else a substring."""
    if needle == "*":
        return True
    parts = [p.strip() for p in needle.split("+") if p.strip()]
    return bool(parts) and all(p in hay for p in parts)


def _default_prompt(laui, name):
    """Mirrors the inbox Execute button (DocWikiDetailPanel.execute)."""
    return ('Work on doc_wiki ' + laui + ' ("' + name + '"). Read it with get_catalog_item '
            '(use search_wiki if it helps). If your skill says how to handle a card like this (a synced file, PR or message), follow its steps and its way of finishing instead of drafting a document. '
            'Otherwise do the work, then call update_wiki(wiki_laui="' + laui
            + '", status="needs_review", child_content=<the drafted document>, '
              'child_summary=<a one-line summary>).')


def _stamp(base, token, laui, agent, thread_laui):
    _post(base, token, "/am/wiki/update",
          {"wiki_laui": laui, "status": "in_progress", "thread_laui": thread_laui, "assigned_agent_laui": agent})


def _invoke_one(base, token, agent, card):
    laui = str(card.get("laui"))
    name = str(card.get("name") or "request")
    res = _post(base, token, "/am/agent_task/run",
                {"agent_task_laui": str(agent), "prompt": _default_prompt(laui, name), "source_wiki_laui": laui})
    if not res:
        return 0
    _stamp(base, token, laui, agent, res.get("thread_laui"))
    return 1


def _invoke_batched(base, token, agent, cards):
    lauis = [str(c.get("laui")) for c in cards]
    listing = "\\n".join('- doc_wiki ' + str(c.get("laui")) + ' ("' + str(c.get("name") or "") + '")'
                         for c in cards)
    prompt = ("Work on these " + str(len(cards)) + " request cards together:\\n" + listing
              + '\\n\\nFor each, read it with get_catalog_item (use search_wiki if it helps). If your skill says how to handle a card like this (a synced file, PR or message), follow its steps and its way of finishing instead of drafting a document. '
                'Otherwise do the '
                'work, then call update_wiki(wiki_laui=<that card\\'s laui>, status="needs_review", '
                'child_content=<the drafted document>, child_summary=<a one-line summary>).')
    res = _post(base, token, "/am/agent_task/run",
                {"agent_task_laui": str(agent), "prompt": prompt, "source_wiki_laui": lauis[0], "source_wiki_lauis": lauis})
    if not res:
        return 0
    thread_laui = res.get("thread_laui")
    for laui in lauis:
        _stamp(base, token, laui, agent, thread_laui)
    return len(lauis)


def run(least_action_action_object, **kwargs):
    token = least_action_action_object.get("user_access_token")
    team_laui = kwargs.get("team_laui")
    source = str(kwargs.get("source") or "").strip()
    conditions = kwargs.get("conditions") or []
    mode = str(kwargs.get("mode") or "per_email").strip()

    if not token or not team_laui or not conditions:
        log_info("action", "invoke_agent", "skip",
                 "nothing to do (missing token/team/conditions)")
        return True

    base = _base()
    task = least_action_action_object.get("task") or {}
    task_laui = task.get("laui") or task.get("_id")

    card_lauis = _synced_card_lauis(base, token, task_laui, team_laui, source,
                                    task.get("last_run_session_id"))
    if not card_lauis:
        log_info("action", "invoke_agent", "no_cards", "no newly-synced cards to route")
        return True

    # first-match-wins grouping: agent_laui -> [card dicts]
    groups = {}
    order = []
    for laui in card_lauis:
        card = _get_item(base, token, laui)
        if not card or card.get("item_type") != "doc_wiki":
            continue
        hay = " ".join([x for x in (
            card.get("email_subject"), card.get("summary"), card.get("email_from"),
            card.get("name"), " ".join(str(t) for t in (card.get("tags") or [])),
        ) if x]).lower()
        for cond in conditions:
            needle = str(cond.get("subtext") or "").strip().lower()
            agent = cond.get("agent_laui")
            if needle and agent and _matches(needle, hay):
                if agent not in groups:
                    groups[agent] = []
                    order.append(agent)
                groups[agent].append(card)
                break

    invoked = 0
    for agent in order:
        cards = groups[agent]
        if mode == "batched":
            invoked += _invoke_batched(base, token, agent, cards)
        else:
            for card in cards:
                invoked += _invoke_one(base, token, agent, card)

    log_info("action", "invoke_agent", "done",
             "cards=" + str(len(card_lauis)) + " matched_agents=" + str(len(order))
             + " invoked=" + str(invoked) + " mode=" + mode)
    return True
'''}

bashblock = {"main.sh": "#!/bin/bash\nset -e\necho \"LeastActionInvokeAgent: no extra dependencies (requests ships with the backend).\"\n"}

# Set by the Connect-a-tool wizard when the connector has post-sync agent rules.
# team_laui: the team whose Requests inbox the sync fills.
# source:    the connector's source tag on each card (e.g. "gmail" / "slack").
# conditions: ordered [{subtext, agent_laui}] — first match wins per card.
# mode:      "per_email" (one thread per card) | "batched" (one thread per condition).
action_variables = {"team_laui": "", "source": "", "conditions": [], "mode": "per_email"}

connection = {}

prompt = (
    "Create a synchronous post_action that routes freshly-synced request cards to agents and "
    "returns true/false. Read team_laui, source, conditions ([{subtext, agent_laui}]) and mode "
    "from action_variables, and the executor's user_access_token from the action object. Find the "
    "cards created this run via the parent task's last_run_output.created_lauis (fallback: new + "
    "same-source cards under <team>/Requests). Build a lowercased haystack per card from "
    "email_subject + summary + email_from + name + tags; assign each card to the first condition whose "
    "subtext matches (substring; * = any; a + b = all parts) (first match wins). For each agent group, POST /am/agent_task/run "
    "with a default 'act on this request and update_wiki to needs_review' prompt (per_email: once per "
    "card with source_wiki_laui and agent_task_laui: agent; batched: once for all cards with source_wiki_lauis), then POST "
    "/am/wiki/update {status:in_progress, thread_laui, assigned_agent_laui, wiki_laui: card} for each card. "
    "Authorize every call with the user_access_token cookie. No async, no threading; never raise — "
    "return True on completion."
)

description = """
Post-sync agent router (a synchronous post_action). Attached to a connector's sync task, it takes the
request cards created that run, matches each against user-defined subtext conditions (first match wins),
and invokes the matched condition's agent on them — the automated equivalent of selecting an inbox card
and clicking Execute (same run_agent_task + update_wiki writeback and card state changes). Supports one
thread per card (per_email) or one thread per condition (batched). Reads team_laui/source/conditions/mode
from action_variables and acts as the connecting user via the executor's user_access_token.
"""

publisher = "LeastActionLabs"

metadata = {
    "service": "LeastAction",
    "category": "Connectors",
    "tags": ["agent", "post-action", "connector", "sync", "router", "inbox", "requests", "automation"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
