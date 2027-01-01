# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Compiles an agent_task's ``subagents`` config into deepagents ``SubAgent``
specs. 100% data-driven: which subagents exist, and what skills/tools each
gets, lives entirely in catalog item documents (the parent's ``subagents``
list and each subagent's own ``skill_lauis``/``tool_allowlist``) — nothing is
hardcoded in this module beyond the compilation mechanics.
"""

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel

from src.core.am.config import AMConfig
from src.core.am.celery.engine import prompting
from src.core.am.celery.engine.middleware import budget_middlewares, budget_prompt_paragraph
from src.core.am.celery.engine.models import build_chat_model
from src.core.am.celery.engine.tools import OnToolEvent, ToolGuard, make_langchain_tools
from src.core.am.mcp.client import AMMCPClient
from src.core.am.celery.schema import AgentRunContext, SubAgentRef, ToolGrant
from src.common.logger.logger import log_error
from src.core.celery.client import APIClient


def _build_model(
    connection: dict, cfg: AMConfig, usage_cb: BaseCallbackHandler | None = None
) -> BaseChatModel:
    return build_chat_model(connection, cfg, callbacks=[usage_cb] if usage_cb else None)


def dedupe_name(name: str, seen: set[str]) -> str:
    """``name``, suffixed until it is unique within ``seen`` (which it joins).

    deepagents SubAgent names must be unique within one ``create_deep_agent``
    call, and the final name is what the lead passes as ``subagent_type``. That
    makes the suffix rule load-bearing rather than defensive: referencing ONE
    subagent item five times is how a parallel run gets five separately
    addressable workers ("Reviewer", "Reviewer-2", …), and anything that has to
    name those workers up front (a pre-turn that writes a wave plan into the
    lead's opening block) must arrive at the same names.
    """
    base, i, out = name, 2, name
    while out in seen:
        out = f"{base}-{i}"
        i += 1
    seen.add(out)
    return out


async def compile_subagents(
    api: APIClient,
    cfg: AMConfig,
    ctx: AgentRunContext,
    mcp: AMMCPClient,
    subagent_refs: list[SubAgentRef],
    parent_connection: dict,
    on_tool_event: OnToolEvent,
    ancestry: list[str],
    usage_cb: BaseCallbackHandler | None = None,
    guard: ToolGuard | None = None,
) -> tuple[list[dict], dict[str, int]]:
    """Returns ``(specs, budgets)``: a list of deepagents ``SubAgent`` dicts
    (name/description/system_prompt/tools/model/middleware), one per
    resolvable, non-cyclic, in-depth reference, plus each compiled subagent's
    tool-call budget by name (for transcript/UI progress). A subagent that
    fails to resolve (deleted item, cycle, depth limit) is skipped with a log
    line rather than failing the whole run — the parent still gets its other
    subagents and its own tools. ``guard`` (timeout/cancel/nudge) is applied
    to every subagent tool, which is the only channel those signals have into
    a subagent's otherwise-opaque blocking ``.ainvoke()``."""
    if not subagent_refs:
        return [], {}
    if len(ancestry) >= cfg.max_subagent_depth:
        log_error(
            "am",
            "engine.subagents",
            "depth_limit",
            f"thread={ctx.thread_laui} ancestry={ancestry} hit max_subagent_depth={cfg.max_subagent_depth}",
        )
        return [], {}

    ancestry_set = set(ancestry)
    out: list[dict] = []
    budgets: dict[str, int] = {}
    seen_names: set[str] = set()

    for ref in subagent_refs:
        laui = str(ref.laui)
        if laui in ancestry_set:
            log_error(
                "am",
                "engine.subagents",
                "cycle",
                f"thread={ctx.thread_laui} skipping cyclic subagent {laui}",
            )
            continue
        try:
            sub_item = await api.get_item(ctx.user_access_token, laui, ctx.session_id)
        except Exception as e:
            log_error("am", "engine.subagents", "load_failed", f"{laui}: {e}")
            continue

        overrides = ref.overrides
        skill_lauis = overrides.skill_lauis if overrides else None
        skills = await prompting.gather_skills(api, ctx, sub_item, laui, skill_lauis=skill_lauis)
        # A first-class `subagent` item carries its instructions inline in
        # `content`; an agent_task used as a delegate carries them via skills.
        # Support both: prepend the inline content when present.
        inline = getattr(sub_item, "content", None)
        if inline:
            skills = [{"content": inline}, *skills]
        # Per-delegation tool-call budget: parent override > the subagent item's
        # own max_tool_calls > install default. Told to the subagent up front
        # (static paragraph) and enforced + live-counted by budget_middlewares.
        budget = (
            (overrides.max_tool_calls if overrides else None)
            or getattr(sub_item, "max_tool_calls", None)
            or cfg.default_subagent_max_tool_calls
        )
        budget = max(1, int(budget))
        system_prompt = prompting.build_system_prompt(skills)
        system_prompt = f"{system_prompt}\n\n{budget_prompt_paragraph(budget)}"

        # The name is also what the lead passes as `subagent_type` when it calls
        # the `task` tool, so it must match the attribution stamped below.
        name = dedupe_name(getattr(sub_item, "name", None) or laui, seen_names)

        grants: list[ToolGrant] | None = (
            overrides.tool_allowlist if overrides and overrides.tool_allowlist is not None else None
        )
        if grants is None:
            raw_grants = getattr(sub_item, "tool_allowlist", None)
            grants = (
                [ToolGrant(**g) if isinstance(g, dict) else g for g in raw_grants]
                if raw_grants
                else None
            )

        # deepagents runs a subagent via a blocking .ainvoke() inside the `task`
        # tool, so its internal steps never surface in the parent's astream.
        # Binding the subagent's name into its tools' on_tool_event is the only
        # way its tool calls reach the transcript — the deep engine records
        # events that carry a `subagent` and skips the rest (the parent's own
        # tools are already mirrored from astream).
        def _sub_event(kind: str, tname: str, payload: dict, _n: str = name) -> Any:
            return on_tool_event(kind, tname, {**payload, "subagent": _n})

        tools = await make_langchain_tools(
            mcp,
            grants,
            api,
            _sub_event,
            cfg=cfg,
            guard=guard,
            user_token=ctx.user_access_token,
            team_laui=getattr(sub_item, "team_laui", None),
        )

        sub_conn = parent_connection
        conn_laui = getattr(sub_item, "connection_laui", None)
        if conn_laui:
            try:
                conn_item = await api.get_item(
                    ctx.user_access_token, str(conn_laui), ctx.session_id
                )
                sub_conn = getattr(conn_item, "content", None) or parent_connection
            except Exception:
                pass
        model = _build_model(sub_conn, cfg, usage_cb)

        spec: dict[str, Any] = {
            "name": name,
            "description": getattr(sub_item, "description", None) or f"Delegate to {name}.",
            "system_prompt": system_prompt,
            "tools": tools,
            "model": model,
            # Graceful per-delegation budget. Without this a subagent runs under
            # deepagents' bound recursion_limit of 9_999 — effectively unbounded.
            "middleware": budget_middlewares(budget),
        }
        out.append(spec)
        budgets[name] = budget

    return out, budgets
