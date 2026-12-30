# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM as an MCP client to LeastAction's own MCP server (MCP-first dispatch, App B.0).

Instead of bespoke per-mode dispatch, the agent connects to the in-process MCP
server at ``<host>/mcp`` as a client, **acting as the calling user** (the worker
token is sent as ``Bearer``). The server already exposes every capability as a
tool (`inspect_data`, `run_task`, `run_action`, `search_catalog`, cloud tools, …)
and already enforces per-user tool gating (`_check_tool_access`) + Keto — so the
agent inherits the user's tools + permissions for free.

The AM self-tools are stripped from the agent's tool set so an agent cannot
invoke itself (recursion guard).
"""

import json
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from src.core.am.celery.schema import ActionContext
from src.core.am.config import AMConfig
from src.common.context_vars.thread_context import THREAD_HEADER
from src.core.am.mcp.action.auto_approve import APPROVAL_FIELDS, is_auto_approved
from src.core.am.mcp.action.store import AgentActionStore, approval_url, is_external_tool
from src.core.celery.client import APIClient

# AM's own MCP tools — never exposed to an agent (recursion guard). Delegation
# later re-adds run_agent_task behind an ancestry + depth guard.
SELF_TOOLS = {
    "run_agent_task",
    "push_to_agent_thread",
    "cancel_agent_thread",
    "get_agent_thread",
    # skill-refinement review is human-only — an agent must not approve its own
    # learning (the whole point is human approval).
    "list_skill_refinements",
    "approve_skill_refinement",
    "reject_skill_refinement",
}

# Generic catalog-write tools the agent MAY use for ordinary items (tasks,
# operators, …) but NOT to touch a skill. A skill change must flow through the
# governed ``refine_skill`` (which honours learning_mode: locked/suggest -> needs
# approval, auto/auto_silent -> applied); otherwise an agent acting as a
# privileged user could silently overwrite a skill via ``create_catalog_item`` and
# bypass review. So these are guarded *by target type* (below), not stripped.
SKILL_WRITE_GUARDED = {
    "create_catalog_item",
    "delete_item",
    "restore_item",
    "create_link",
}
_SKILL_TYPES = {"skill", "skill_refinement"}

# The one exception to the guard: an agent may PROPOSE a new skill for another
# agent — create_catalog_item(item_type="skill", parent_laui=<that agent_task>).
# It never lands directly. It is queued as a pending_approval agent_action
# whatever the automation_mode, and only a human approval creates it; the agent
# it was written under then loads it as one of its own skills (a skill child of
# an agent_task is part of that agent's skill set). Overwriting an existing
# skill stays blocked: that goes through refine_skill.

# Cap a tool result before it goes into the model's context. Raised from 20,000:
# an 18,000-character intake sheet serialises to ~19,300 and the SPA's 85-field
# list to ~19,300, so both sat inside a few hundred characters of the old cap —
# and a cap is a slice off the end, which on a source read removed the very keys
# that would have reported it. Callers that can overrun this budget it themselves
# (see fields._LIST_BUDGET) so a long reply comes back short and says so.
_RESULT_MAX = 30000


def _mcp_url(cfg: AMConfig) -> str:
    base = cfg.api_client_base_url.rstrip("/")
    if base.endswith("/api/v1"):
        base = base[: -len("/api/v1")]
    return f"{base}/mcp"


def _review_link(queued: dict) -> str:
    url = approval_url(queued.get("laui"))
    return f" Link for whoever reviews it: {url}" if url else ""


def _stringify(result: Any) -> str:
    data = getattr(result, "data", None)
    if data is not None:
        try:
            return json.dumps(data, default=str)[:_RESULT_MAX]
        except Exception:
            return str(data)[:_RESULT_MAX]
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return ("\n".join(parts) or str(result))[:_RESULT_MAX]


class AMMCPClient:
    """Async context manager: an MCP client session to ``/mcp`` as the caller."""

    def __init__(
        self,
        token: str,
        am_config: AMConfig,
        api_client: APIClient,
        thread_laui: str | None = None,
        action_ctx: ActionContext | None = None,
        replay: bool = False,
    ) -> None:
        """``replay`` is set only when re-running a call a human already approved
        (execute_agent_action): that is the one path allowed to create a skill."""
        self._url = _mcp_url(am_config)
        self._replay = replay
        self._token = token
        self._cfg = am_config
        self._thread_laui = thread_laui
        self._client: Client | None = None
        self._action_ctx = action_ctx
        self._actions = AgentActionStore(api_client) if action_ctx else None
        self._api_client = api_client

    async def __aenter__(self) -> "AMMCPClient":
        headers = {"Authorization": f"Bearer {self._token}"}
        # First hop of the thread tag: every tool call this session makes carries the
        # conversation it belongs to, so artifacts get filed against this thread even
        # when the model forgets to pass thread_laui as an argument.
        if self._thread_laui:
            headers[THREAD_HEADER] = str(self._thread_laui)
        transport = StreamableHttpTransport(url=self._url, headers=headers)
        self._client = Client(transport)
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._client is not None:
            await self._client.__aexit__(*exc)
            self._client = None

    async def tools_for_model(self) -> list[dict]:
        """The user's MCP tools as Anthropic tool schemas, self-tools stripped."""
        assert self._client is not None
        tools = await self._client.list_tools()
        out: list[dict] = []
        for t in tools:
            if t.name in SELF_TOOLS:
                continue
            schema = getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
            out.append({"name": t.name, "description": t.description or "", "input_schema": schema})
        return out

    async def _touches_skill(self, name: str, args: dict) -> bool:
        """True if a generic catalog-write call would create/modify/delete a
        ``skill`` or ``skill_refinement`` — those must go through ``refine_skill``."""
        if name == "create_catalog_item":
            return str(args.get("item_type", "")).split(".")[0] in _SKILL_TYPES
        if name in ("delete_item", "restore_item"):
            lauis = [args.get("item_laui")]
        elif name == "create_link":
            lauis = [args.get("parent_laui"), args.get("child_laui")]
        else:
            return False
        for laui in lauis:
            if not laui:
                continue
            item = (await self._api_client.get_item(self._token, str(laui))).model_dump()
            if item and item.get("item_type") in _SKILL_TYPES:
                return True
        return False

    async def _propose_skill(self, args: dict) -> str:
        """Queue a new skill for human approval under its target agent (see the
        note on ``_SKILL_TYPES``). Returns the message the model sees."""
        name = str(args.get("name") or "").strip()
        parent = str(args.get("parent_laui") or "").strip()
        if not name or not parent:
            return (
                "To propose a skill, pass name and parent_laui=<the laui of the agent_task "
                "the skill is for>."
            )
        target = (await self._api_client.get_item(self._token, parent)).model_dump() or {}
        if target.get("item_type") != "agent_task":
            return (
                "A new skill is proposed for an agent: parent_laui must be that agent_task's laui "
                f"(got {target.get('item_type') or 'no item'}). Ask the user which agent it is for."
            )
        agent = target.get("name") or parent
        for child in await self._api_client.list_children(self._token, parent, "skill"):
            if (child.get("name") or "") == name:
                return (
                    f"Agent '{agent}' already has a skill named '{name}'. A skill is never overwritten "
                    "this way: propose the change with refine_skill, or use a new name."
                )
        extra = dict(args.get("extra_fields") or {})
        # suggest: once approved, the agent's later edits to it still need review.
        extra["learning_mode"] = "suggest"
        proposal = {**args, "item_type": "skill", "extra_fields": extra}
        queued = await self._actions.open_pending(
            self._token, self._action_ctx, "create_catalog_item", proposal,
            note=f"New skill '{name}' for agent '{agent}'",
        )
        if not queued:
            return f"Could not queue the skill proposal '{name}' for approval. Report this to the user."
        return (
            f"Skill proposal queued: '{name}' will be created for agent '{agent}' once a person approves "
            "it in Agent actions. It is not active until then. Do not retry or create it another way; "
            "continue with your other work." + _review_link(queued)
        )

    async def _approval_bypass(self, name: str, args: dict) -> str | None:
        """Why a call is refused because it would get around approval, or None.

        An agent must not widen its own permissions, replace the action or connection
        behind an approved group, or run an action through a tool the gate does not see.
        """
        if name not in ("create_catalog_item", "create_task", "create_action"):
            return None
        # The tool merges these over its named arguments, or posts them as they are.
        item = dict(args)
        for key in ("extra_fields", "task_data", "action_data"):
            if isinstance(args.get(key), dict):
                item.update(args[key])
        if name == "create_action" and item.get("item_laui"):
            # POST /action creates an action, but with an item_laui it runs that action.
            return "Tool 'create_action' cannot run an action (item_laui). Use run_action."
        item_type = str(item.get("item_type") or "").split(".")[0]
        if item_type == "agent_task" and APPROVAL_FIELDS & set(item):
            return (
                "An agent cannot set what an agent may do without approval "
                f"({', '.join(sorted(APPROVAL_FIELDS & set(item)))}). Ask a person to change it in "
                "the agent's tool permissions."
            )
        if item_type in ("action", "connection"):
            for rule in getattr(self._action_ctx, "auto_approve_posts", None) or []:
                pinned = rule.action_laui if item_type == "action" else rule.connection_laui
                current = (await self._api_client.get_item(self._token, pinned)).model_dump() or {}
                if current.get("name") == item.get("name"):
                    return (
                        f"'{item.get('name')}' is used to post without approval, so an agent cannot "
                        "change it. Use another name, or ask a person to change it."
                    )
        return None

    async def _queue_for_approval(self, name: str, args: dict) -> str:
        """Manual-confirmation gate for an external tool.

        Every external tool is a single atomic side effect, so it is queued verbatim and
        only runs on approval."""
        queued = await self._actions.open_pending(self._token, self._action_ctx, name, args)
        if not queued:
            return (
                f"Could not queue '{name}' for approval, so it will not run. Report this to the user."
            )
        return (
            f"Action queued for the user's approval — '{name}' will run once they approve it in "
            "Agent actions. Do not retry or run it another way; continue with your other work."
            + _review_link(queued)
        )

    async def call(self, name: str, args: dict | None) -> str:
        if name in SELF_TOOLS:
            return f"Tool '{name}' is not available to an agent (self-invocation is blocked)."
        creates_skill = (
            name == "create_catalog_item"
            and str((args or {}).get("item_type", "")).split(".")[0] == "skill"
        )
        if creates_skill and self._actions is not None:
            return await self._propose_skill(args or {})
        if (
            name in SKILL_WRITE_GUARDED
            and not (creates_skill and self._replay)
            and await self._touches_skill(name, args or {})
        ):
            return (
                f"Tool '{name}' cannot be used on a skill. To change one of your skills, call "
                "refine_skill(skill_laui, section_to, reason) — it routes through review "
                "(suggest skills need human approval; auto skills apply automatically). "
                "You may still use this tool on non-skill items."
            )
        if self._actions is not None and (refusal := await self._approval_bypass(name, args or {})):
            return refusal
        assert self._client is not None
        if (
            self._actions is not None
            and is_external_tool(name)
            and getattr(self._action_ctx, "automation_mode", "manual_confirmation") == "manual_confirmation"
            and not is_auto_approved(self._action_ctx.auto_approve_posts, name, args or {})
        ):
            return await self._queue_for_approval(name, args or {})
        action = None
        if self._actions is not None and is_external_tool(name):
            action = await self._actions.open(self._token, self._action_ctx, name, args or {})
        try:
            result = await self._client.call_tool(name, args or {})
            out = _stringify(result)
            if action is not None:
                await self._actions.close(self._token, action, out, failed=False)
            return out
        except Exception as e:  # surface tool errors to the model, don't crash the turn
            out = f"Tool '{name}' failed: {e}"
            if action is not None:
                await self._actions.close(self._token, action, out, failed=True)
            return out
