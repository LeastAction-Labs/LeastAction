# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Catalog-backed agent action log — the "Agent actions" tracker.

Only **third-party actions** are recorded — a tool call that writes to an external
service (GitHub PR, Jira issue, email send, Drive edit, Slack message). Internal
platform plumbing (catalog reads/writes, data inspection, skill refinement, wiki
edits) is not an action and is skipped. An agent reaches an external service one way:
``run_action(action_laui, connection_laui)`` runs an ``action`` bound to a
``connection.<service>``; the service is read off that connection's subtype.

Each recorded action is a catalog ``agent_action`` item under ``<agent folder>/
actions``, filed as ``executing`` before the call and flipped to ``done``/``failed``
after with a deterministic, human summary (not the agent's own chatter) and the
external artifact URL. Best-effort: a logging failure never breaks a turn.
"""

import json
import re
import time
import uuid
from dataclasses import dataclass

from src.common.logger.logger import log_error
from src.common.secrets import get_secret
from src.core.celery.client import APIClient

_ACTIONS_FOLDER = "actions"

_ACTION_FIELDS = (
    "name",
    "parent_laui",
    "project_laui",
    "account_laui",
    "service",
    "summary",
    "note",
    "status",
    "agent_task_laui",
    "agent_name",
    "source_wiki_laui",
    "thread_laui",
    "external_url",
    "tool_name",
    "args_summary",
    "call_args",
    "result_summary",
    "user_laui",
    "finished_at",
)

EXTERNAL_TOOLS = {"run_action"}

_SERVICE_BY_HINT = (
    ("git", "GitHub"),
    ("jira", "Jira"),
    ("gmail", "Gmail"),
    ("mail", "Email"),
    ("outlook", "Outlook"),
    ("drive", "Google Drive"),
    ("gcs", "Google Drive"),
    ("onedrive", "OneDrive"),
    ("slack", "Slack"),
    ("notion", "Notion"),
    ("confluence", "Confluence"),
    ("linear", "Linear"),
)

_URL_RE = re.compile(r"https?://[^\s\"'<>)\]}]+")
_ARGS_MAX = 4000
_CALL_ARGS_MAX = 200000  # full replay args — holds a serialized code diff for a queued PR
_RESULT_MAX = 20000
_URL_MAX = 2000


@dataclass
class ActionContext:
    """Per-run identity stamped onto every action the run files (built once per turn)."""

    agent_task_laui: str
    user_laui: str | None = None
    agent_name: str | None = None
    agent_parent_laui: str | None = None
    thread_laui: str | None = None
    source_wiki_laui: str | None = None
    reason: str | None = None
    automation_mode: str = "manual_confirmation"


def approval_url(action_laui: str | None) -> str | None:
    """The link a person opens to review one queued action. The UI resolves it to the
    action's inbox item, or to its chat when there is no inbox item."""
    if not action_laui:
        return None
    base = (get_secret("APP_PUBLIC_URL") or "http://localhost:8080").rstrip("/")
    return f"{base}/agents?action={action_laui}"


def is_external_tool(tool_name: str) -> bool:
    return tool_name in EXTERNAL_TOOLS


def _service_from_hint(hint: str) -> str | None:
    h = (hint or "").lower()
    for needle, label in _SERVICE_BY_HINT:
        if needle in h:
            return label
    return None


def _label_from_item_type(item_type: str) -> str | None:
    """Fallback service label for a connection subtype not in _SERVICE_BY_HINT
    (e.g. ``connection.hubspot`` → ``Hubspot``), so an unknown service is still
    tracked instead of silently dropped."""
    sub = (item_type or "").rsplit(".", 1)[-1].strip()
    if not sub or sub == "connection":
        return None
    return sub.replace("_", " ").title()


def _extract_url(result: str) -> str | None:
    if not result:
        return None
    m = _URL_RE.search(result)
    return m.group(0) if m else None


def _parse(result: str) -> dict:
    try:
        data = json.loads(result)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _args_summary(args: dict) -> str:
    try:
        return json.dumps(args, default=str)[:_ARGS_MAX]
    except Exception:
        return str(args)[:_ARGS_MAX]


def _full_args(args: dict) -> str:
    try:
        return json.dumps(args, default=str)[:_CALL_ARGS_MAX]
    except Exception:
        return "{}"


class AgentActionStore:
    def __init__(self, api_client: APIClient) -> None:
        self.api_client = api_client

    async def _classify(self, token: str, tool_name: str, args: dict) -> tuple[str, str] | None:
        """(service, verb) for a third-party action, or None if not external."""
        if tool_name == "run_action":
            conn_laui = args.get("connection_laui")
            action_name = None
            if args.get("action_laui"):
                act = (await self.api_client.get_item(token, str(args["action_laui"]))).model_dump() or {}
                action_name = act.get("name")
                conn_laui = conn_laui or act.get("connection_laui")
            service = None
            if conn_laui:
                conn = (await self.api_client.get_item(token, str(conn_laui))).model_dump() or {}
                it = str(conn.get("item_type") or "")
                service = _service_from_hint(it) or _label_from_item_type(it)
            service = service or "External"
            verb = f"Run {action_name}" if action_name else "Run action"
            return service, verb
        if tool_name == "create_catalog_item" and str(args.get("item_type", "")).startswith("skill"):
            # A skill an agent proposed for another agent (AMMCPClient._propose_skill).
            return "LeastAction", f"Create skill {args.get('name') or ''}".strip()
        return None

    async def _actions_folder(self, token: str, ac: ActionContext) -> str | None:
        parent = ac.agent_parent_laui
        if not parent:
            agent = (await self.api_client.get_item(token, str(ac.agent_task_laui))).model_dump() or {}
            parent = agent.get("parent_laui")
        if not parent:
            return None
        return await self.api_client.ensure_subfolder(token, str(parent), _ACTIONS_FOLDER)

    async def _open(
        self, token: str, ac: ActionContext, tool_name: str, args: dict, status: str,
        note: str | None = None,
    ) -> dict | None:
        spec = await self._classify(token, tool_name, args or {})
        if not spec:
            return None
        service, verb = spec
        folder = await self._actions_folder(token, ac)
        if not folder:
            log_error("am", "am.action", "open", f"no actions folder for {ac.agent_task_laui}")
            return None
        finfo = (await self.api_client.get_item(token, folder)).model_dump() or {}
        payload = {
            "item_type": "agent_action",
            "name": f"{service} · {verb} · {uuid.uuid4().hex[:6]}"[:255],
            "parent_laui": str(folder),
            "project_laui": finfo.get("project_laui"),
            "account_laui": finfo.get("account_laui"),
            "service": service,
            "summary": verb,
            "note": (note or ac.reason or "").strip() or None,
            "status": status,
            "agent_task_laui": str(ac.agent_task_laui),
            "agent_name": ac.agent_name,
            "source_wiki_laui": str(ac.source_wiki_laui) if ac.source_wiki_laui else None,
            "thread_laui": str(ac.thread_laui) if ac.thread_laui else None,
            "tool_name": tool_name,
            "args_summary": _args_summary(args or {}),
            "call_args": _full_args(args or {}),
            "user_laui": str(ac.user_laui) if ac.user_laui else None,
        }
        res = await self.api_client.create_item(token, payload)
        if not res:
            return None
        if status == "pending_approval":
            return {**payload, "laui": str(res.get("item_laui") or res.get("laui") or "") or None}
        return payload

    async def open(self, token: str, ac: ActionContext, tool_name: str, args: dict) -> dict | None:
        try:
            return await self._open(token, ac, tool_name, args, "executing")
        except Exception as e:
            log_error("am", "am.action", "open", f"{tool_name}: {e}")
            return None

    async def open_pending(
        self, token: str, ac: ActionContext, tool_name: str, args: dict, note: str | None = None,
    ) -> dict | None:
        """Queue an external action for human approval instead of running it — a
        pending_approval agent_action carrying the full call_args for later replay.
        ``note`` overrides the card's description (e.g. the files a queued PR will change).
        The returned dict also carries the new item's ``laui`` (for ``approval_url``)."""
        try:
            return await self._open(token, ac, tool_name, args, "pending_approval", note=note)
        except Exception as e:
            log_error("am", "am.action", "open_pending", f"{tool_name}: {e}")
            return None

    def writable(self, item: dict) -> dict:
        """A clean create-payload from a loaded agent_action record: only the
        columns /catalog/create accepts (no laui/created_at/server metadata), so
        the upsert on parent_laui+name transitions the same item in place."""
        payload = {k: item.get(k) for k in _ACTION_FIELDS if item.get(k) is not None}
        payload["item_type"] = "agent_action"
        return payload

    async def set_status(self, token: str, item: dict, status: str) -> dict | None:
        """Flip an existing action's status (upsert on the parent_laui+name key)."""
        try:
            payload = self.writable(item)
            payload["status"] = status
            await self.api_client.create_item(token, payload)
            return payload
        except Exception as e:
            log_error("am", "am.action", "set_status", f"{item.get('laui')}: {e}")
            return None

    async def close(self, token: str, payload: dict | None, result: str, failed: bool) -> None:
        if not payload:
            return
        try:
            payload = dict(payload)
            data = _parse(result)
            status = data.get("status")
            result_failed = failed or status in ("failed", "error") or data.get("result") is False
            no_changes = not result_failed and status == "no_changes"
            payload["status"] = "failed" if result_failed else ("skipped" if no_changes else "done")
            payload["result_summary"] = (result or "")[:_RESULT_MAX] or None
            summary, url = _summarize(payload.get("tool_name", ""), payload.get("summary", ""), data, result_failed)
            payload["summary"] = summary
            url = url or _extract_url(result or "")
            payload["external_url"] = url[:_URL_MAX] if url else None
            payload["finished_at"] = time.time()
            await self.api_client.create_item(token, payload)
        except Exception as e:
            log_error("am", "am.action", "close", f"{payload.get('tool_name')}: {e}")


def _summarize(tool_name: str, verb: str, data: dict, failed: bool) -> tuple[str, str | None]:
    """Deterministic 'what happened' summary + external URL from the parsed tool result."""
    if failed:
        return f"{verb} — failed", None
    return verb, data.get("url") or data.get("html_url")
