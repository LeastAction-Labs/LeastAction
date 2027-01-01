# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The deepagents execution engine: one agent_task turn as a LangGraph run.

Same external contract as ``AgentChatLoop.run`` (same ``AgentRunContext`` in,
same result dict out) so ``src.core.am.operators.dispatch`` can route between the
two engines transparently. Unlike the legacy engine, history/state across
turns lives in the LangGraph checkpointer (keyed by ``thread_laui``), not in
``CheckpointRepository`` — AM's Mongo threads/transcripts stay the UI source
of truth regardless of which engine ran a turn.
"""

import asyncio
import contextlib
import threading
import uuid
from typing import Any

from bson.objectid import ObjectId
from deepagents import create_deep_agent
from langchain.agents.middleware.human_in_the_loop import InterruptOnConfig
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from pydantic_mongo import PydanticObjectId

from src.core.am.celery.proxy.memory import MemoryProxy
from src.core.am.celery.proxy.thread import ThreadProxy
from src.core.am.celery.schema import ActionContext, SubAgentRef, ToolGrant
from src.core.am.config import AMConfig
from src.core.am.celery.engine import prompting
from src.core.am.celery.engine.middleware import (
    PushInjectMiddleware,
    budget_middlewares,
    budget_prompt_paragraph,
)
from src.core.am.celery.engine.models import (
    build_chat_model,
    explain_failure,
    model_id,
    service_tier,
)
from src.core.am.celery.engine.pricing import UsageAccumulator
from src.core.am.celery.engine.subagents import compile_subagents
from src.core.am.celery.engine.tools import (
    ToolGuard,
    builtin_exclusion_middleware,
    make_langchain_tools,
)
from src.core.am.mcp.client import AMMCPClient
from src.core.am.schema import Role
from src.core.am.celery.schema import AgentRunContext
from src.common.logger.logger import log_error, log_info
from src.core.am.thread.schema import ThreadState
from src.core.am.wiki.api_request import WikiUpdateRequest
from src.core.api.utils import convert_objectid_to_str
from src.core.celery.client import APIClient


def _message_text(m: Any) -> str:
    """The human-readable text of an AIMessage.

    Anthropic returns content as a list of blocks ([{type: text}, {type:
    tool_use}, ...]). ``str()`` on that dumps the raw Python repr into the chat
    (tool_use ids and all), so pull out the text blocks and join them.
    """
    content = getattr(m, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
        ).strip()
    return str(content or "")


def _reasoning_text(m: Any) -> str:
    """The thinking/reasoning trace of an AIMessage, if it carries one.

    A reasoning model interleaves its scratchpad with its answer in the content
    block list. ``_message_text`` keeps only ``type == "text"``, so the trace is
    already excluded from the chat bubble — this pulls it out separately so the
    transcript can show it as a collapsed "thinking" line.

    Two block shapes, because the providers disagree: Bedrock Converse nests the
    text one level down (``{"type": "reasoning_content", "reasoning_content":
    {"text": ...}}``, which is what Qwen 3 returns), while Anthropic extended
    thinking is flat (``{"type": "thinking", "thinking": ...}``). Handling both
    means turning thinking on for Claude later needs no further change.
    """
    content = getattr(m, "content", "")
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "reasoning_content":
            inner = b.get("reasoning_content")
            # Converse streams this as a dict; be tolerant of a bare string.
            if isinstance(inner, dict):
                parts.append(str(inner.get("text") or ""))
            elif isinstance(inner, str):
                parts.append(inner)
        elif b.get("type") == "thinking":
            parts.append(str(b.get("thinking") or ""))
    return "".join(parts).strip()


def _tool_activity(name: str, args: dict) -> str:
    import json

    try:
        a = json.dumps(args, default=str)
    except Exception:
        a = str(args)
    if len(a) > 160:
        a = a[:160] + "…"
    return f"{name} {a}"


class DeepAgentEngine:
    def __init__(
        self,
        api_client: APIClient,
        thread_manager: ThreadProxy,
        am_config: AMConfig,
        checkpointer: BaseCheckpointSaver,
    ) -> None:
        self.api = api_client
        self.tm = thread_manager
        self.cfg = am_config
        self.checkpointer = checkpointer
        self.memory = MemoryProxy(am_config, api_client)

    async def _append(
        self, ctx: AgentRunContext, role: Role, content: str, meta: dict | None = None
    ) -> None:
        await self.tm.append_turn(
            role=role,
            content=content,
            thread_laui=ObjectId(ctx.thread_laui),
            meta=meta,
            auth_token=ctx.user_access_token,
        )

    async def _resolve_connection(self, ctx: AgentRunContext, item: Any) -> dict:
        conn_laui = getattr(item, "connection_laui", None)
        if not conn_laui:
            return {}
        conn_item = await self.api.get_item(ctx.user_access_token, str(conn_laui), ctx.session_id)
        return getattr(conn_item, "content", None) or {}

    async def _watch_cancel(
        self,
        ctx: AgentRunContext,
        thread_laui: PydanticObjectId,
        cancel_event: threading.Event,
        consume_ref: dict[str, Any] | None = None,
    ) -> None:
        """Sets ``cancel_event`` when the thread is cancelled and hard-cancels
        the in-flight stream-consumption task (``consume_ref["task"]``) — the
        event alone is only checked between astream chunks, which never fire
        while a subagent's blocking ``.ainvoke()`` holds the turn."""
        try:
            await self.tm.wait_cancelled(
                thread_laui, ctx.user_access_token, self.cfg.cancel_poll_interval
            )
            cancel_event.set()
            task = (consume_ref or {}).get("task")
            if task is not None and not task.done():
                task.cancel()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log_error("am", "DeepAgentEngine", "_watch_cancel", f"thread={thread_laui}: {e}")

    async def _heartbeat_loop(
        self, thread_laui: PydanticObjectId, ctx: AgentRunContext, interval: float = 15.0
    ) -> None:
        """Liveness beacon while this worker owns the run; a running thread whose
        heartbeat goes stale is reconciled to ERROR on the next API read."""
        while True:
            try:
                await self.tm.heartbeat(thread_laui, ctx.user_access_token)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log_error("am", "DeepAgentEngine", "_heartbeat_loop", f"thread={thread_laui}: {e}")
            await asyncio.sleep(interval)

    async def _redispatch_if_pushes_pending(self, ctx: AgentRunContext) -> bool:
        """Last line of defence for "no mid-run message is ever lost".

        A push that lands between this run's final drain and the moment its
        terminal state is written is orphaned by both halves of the transport:
        the engine has stopped draining, and the push endpoint only starts a
        turn for a thread that is *already* terminal — this one still read as
        ``running``. Close that window by starting the turn from here.
        """
        try:
            if await self.tm.pending_push_count(ctx.thread_laui) <= 0:
                return False
            from src.core.am.celery.client import dispatch_agent_run

            await self.tm.set_state(ctx.thread_laui, ThreadState.SCHEDULED, ctx.user_access_token)
            dispatch_agent_run(
                convert_objectid_to_str(
                    AgentRunContext(
                        agent_task_laui=ctx.agent_task_laui,
                        thread_laui=ctx.thread_laui,
                        session_id=uuid.uuid4().hex,
                        calling_user_laui=ctx.calling_user_laui,
                        user_access_token=ctx.user_access_token,
                        project_laui=ctx.project_laui,
                        account_laui=ctx.account_laui,
                        ancestry=list(ctx.ancestry),
                    ).model_dump()
                )
            )
            log_info(
                "am",
                "DeepAgentEngine",
                "_redispatch",
                f"thread={ctx.thread_laui} late push -> new turn",
            )
            return True
        except Exception as e:
            log_error("am", "DeepAgentEngine", "_redispatch", f"thread={ctx.thread_laui}: {e}")
            return False

    async def _link_wiki_thread(self, ctx: AgentRunContext, wiki_laui: PydanticObjectId) -> None:
        try:
            await self.api.wiki_update(
                WikiUpdateRequest(
                    wiki_laui=wiki_laui,
                    thread_laui=ctx.thread_laui,
                    assigned_agent_laui=ctx.agent_task_laui,
                ),
                ctx.user_access_token,
            )
        except Exception as e:
            log_error("am", "DeepAgentEngine", "_link_wiki_thread", f"{wiki_laui}: {e}")

    async def _mirror_update(
        self,
        ctx: AgentRunContext,
        namespace: tuple,
        chunk: dict,
        task_calls: dict[str, str],
        tool_ids: dict[str, str],
        sub_budgets: dict[str, int] | None = None,
        active_delegation: dict[str, str] | None = None,
        action_ctx: ActionContext | None = None,
    ) -> None:
        """Turns one LangGraph ``updates`` stream chunk into transcript activity
        turns **for the lead agent only**. Cost is tracked separately by the
        run's ``UsageAccumulator`` callback, so this method is display-only.
        ``task_calls`` is a run-lived map of a ``task`` tool-call id -> the
        subagent name, so the matching ToolMessage (which carries no name) can
        still be resolved to a ``subagent_end``.

        ``active_delegation`` is a run-lived map of subagent name -> the tool-call
        id of the delegation currently in flight for that name. Set here when a
        ``task`` call starts and cleared when it ends, it is how ``on_tool_event``
        stamps each of a subagent's inner tool turns with the delegation instance
        they belong to (``meta.delegation``) — so the UI can tell a subagent's
        second delegation apart from its first instead of merging them.

        A delegated subagent's inner graph streams here too (``subgraphs=True``),
        nested under the parent's ``task`` tool node — but that namespace only
        ever carries the parent's opaque ``tools:<uuid>`` task id, never the
        SubAgent's name, so those chunks CANNOT be attributed from the stream.
        Mirroring them here would both misattribute the subagent's work to the
        lead (polluting the main tab) and double-record it, because
        ``compile_subagents`` already binds each subagent's name into its tools'
        ``on_tool_event``. So: top-level chunks only — subagent activity reaches
        the transcript exclusively through that callback.
        """
        if namespace:
            return
        subagent = None
        for _node, payload in (chunk or {}).items():
            if not isinstance(payload, dict):
                continue
            messages = payload.get("messages") or []
            for m in messages:
                if isinstance(m, AIMessage):
                    # Reasoning first: it is the thinking that PRECEDED whatever
                    # this message went on to do, so it must be recorded before
                    # that message's tool calls. Empty for non-reasoning models,
                    # which therefore see no behaviour change at all.
                    #
                    # Lead agent only, like everything else in this method. A
                    # subagent's reasoning cannot reach here: it runs inside a
                    # blocking .ainvoke() in the `task` tool, and the one channel
                    # out of it (on_tool_event) carries tool calls/results only,
                    # never model messages. Its thinking is summarised by the
                    # findings it reports back in `subagent_end`.
                    reasoning = _reasoning_text(m)
                    if reasoning:
                        await self._append(
                            ctx,
                            Role.TOOL,
                            "thinking",
                            meta={
                                "kind": "reasoning",
                                "text": reasoning[:8000],
                                "subagent": subagent,
                            },
                        )
                    # Stamp the lead agent's stated intent for this turn onto the
                    # action context, so any external tool call it is about to make
                    # is logged with the agent's own reasoning as its note (mirrors
                    # the tool-loop path). Set before the tool node runs.
                    if action_ctx is not None and m.tool_calls:
                        action_ctx.reason = (_message_text(m) or reasoning).strip() or None
                    for tc in m.tool_calls or []:
                        name, args = tc.get("name", ""), tc.get("args") or {}
                        if name == "write_todos":
                            await self._append(
                                ctx,
                                Role.TOOL,
                                "updated plan",
                                meta={
                                    "kind": "todos",
                                    "todos": args.get("todos") or [],
                                    "subagent": subagent,
                                },
                            )
                        elif name == "task":
                            sub_name = args.get("subagent_type")
                            tc_id = tc.get("id")
                            if tc_id and sub_name:
                                task_calls[tc_id] = sub_name
                                # Mark this delegation as the one in flight for
                                # this subagent name, so its inner tool turns can
                                # be stamped with the same delegation id below.
                                if active_delegation is not None:
                                    active_delegation[sub_name] = tc_id
                            await self._append(
                                ctx,
                                Role.TOOL,
                                f"delegating to {sub_name or '?'}",
                                meta={
                                    "kind": "subagent_start",
                                    "subagent": sub_name,
                                    "delegation": tc_id,
                                    "description": args.get("description", ""),
                                    # tool-call budget for this delegation — the UI
                                    # renders "N/budget calls" progress from it.
                                    "budget": (sub_budgets or {}).get(sub_name or ""),
                                },
                            )
                        else:
                            tc_id = tc.get("id")
                            if tc_id:
                                tool_ids[tc_id] = name
                            await self._append(
                                ctx,
                                Role.TOOL,
                                _tool_activity(name, args),
                                meta={
                                    "kind": "tool_call",
                                    "tool": name,
                                    "args": args,
                                    "subagent": subagent,
                                },
                            )
                            if (
                                name == "update_wiki"
                                and args.get("wiki_laui")
                                and not args.get("step")
                            ):
                                await self._link_wiki_thread(ctx, ObjectId(args["wiki_laui"]))
                elif isinstance(m, ToolMessage):
                    # The `task` result ToolMessage carries no `name`, so match
                    # it back to its subagent by tool_call_id instead. Keep the
                    # full reported text (it's the subagent's draft/findings the
                    # user wants to read) — cap generously, not at 200 chars.
                    content = str(m.content or "")[:8000]
                    tc_id = getattr(m, "tool_call_id", None)
                    sub_name = task_calls.pop(tc_id, None) if tc_id else None
                    if sub_name:
                        # This delegation is over — stop stamping its id onto any
                        # further inner tool events for this name.
                        if (
                            active_delegation is not None
                            and active_delegation.get(sub_name) == tc_id
                        ):
                            active_delegation.pop(sub_name, None)
                        await self._append(
                            ctx,
                            Role.TOOL,
                            "subagent finished",
                            meta={
                                "kind": "subagent_end",
                                "subagent": sub_name,
                                "delegation": tc_id,
                                "result": content,
                            },
                        )
                    else:
                        # A parent (lead) tool result — pair it with its call by
                        # tool_call_id so the UI can show the result under it.
                        tool_name = tool_ids.pop(tc_id, None) if tc_id else None
                        await self._append(
                            ctx,
                            Role.TOOL,
                            "result",
                            meta={
                                "kind": "tool_result",
                                "tool": tool_name,
                                "result": content[:4000],
                                "subagent": subagent,
                            },
                        )

    async def _is_thread_cancelled(self, thread_laui: PydanticObjectId, ctx: AgentRunContext):
        return (await self.api.get_thread(thread_laui, ctx.user_access_token)).cancel_requested

    async def run(self, ctx: AgentRunContext) -> dict:
        thread_laui = ctx.thread_laui

        if await self._is_thread_cancelled(thread_laui, ctx):
            await self.tm.set_state(thread_laui, ThreadState.CANCELLED, ctx.user_access_token)
            return {"thread_laui": thread_laui, "state": ThreadState.CANCELLED.value}

        await self.tm.set_state(thread_laui, ThreadState.RUNNING, ctx.user_access_token)
        log_info(
            "am", "DeepAgentEngine", "run", f"start thread={thread_laui} task={ctx.agent_task_laui}"
        )

        # Liveness beacon for the whole run — cancelled in the finally below. A
        # SIGKILLed worker can't update state, so the API reconciles a running
        # thread with a stale heartbeat to ERROR instead of leaving a zombie.
        heartbeat_task = asyncio.create_task(self._heartbeat_loop(thread_laui, ctx))
        # Bound before the try so the handler below can name the connection a
        # failure came from — it stays empty if we die before resolving one, and
        # explain_failure declines to guess in that case.
        connection: dict = {}
        try:
            item = await self.api.get_item(
                ctx.user_access_token, str(ctx.agent_task_laui), ctx.session_id
            )
            connection = await self._resolve_connection(ctx, item)

            skills = await prompting.gather_skills(self.api, ctx, item, str(ctx.agent_task_laui))
            # Pin what this run is actually running on onto the thread, so the UI can
            # show per-conversation skills instead of the agent's current config.
            await self.tm.set_skill_lauis(
                thread_laui, [ObjectId(s.get("laui")) for s in skills], ctx.user_access_token
            )
            memory_context = ""
            if getattr(item, "auto_memory_enabled", True):
                memory_context = await prompting.retrieve_memory_context(self.memory, ctx, item)
            system_prompt = prompting.build_system_prompt(skills, memory_context)

            # A cost-decision "continue" re-dispatch: no new prompt — pick the
            # graph back up from its checkpoint with the ceiling waived.
            continue_run = bool(getattr(ctx, "continue_run", False))

            new_prompts: list[str] = []
            if ctx.resume_payload is None and not continue_run:
                if ctx.prompt:
                    new_prompts.append(ctx.prompt)
                new_prompts.extend(await self.tm.drain_pushes(thread_laui))
                for p in new_prompts:
                    await self._append(ctx, Role.USER, p)
                if not new_prompts:
                    await self.tm.set_state(thread_laui, ThreadState.IDLE, ctx.user_access_token)
                    return {"thread_laui": thread_laui, "state": ThreadState.IDLE.value}

            raw_grants = getattr(item, "tool_allowlist", None)
            grants: list[ToolGrant] | None = (
                [ToolGrant(**g) if isinstance(g, dict) else g for g in raw_grants]
                if raw_grants
                else None
            )
            raw_subs = getattr(item, "subagents", None) or []
            subagent_refs = [SubAgentRef(**s) if isinstance(s, dict) else s for s in raw_subs]

            # One accumulator shared across the lead model, every subagent
            # model, and the post-turn model captures the whole run's token
            # usage — including subagents, whose .ainvoke() never reaches the
            # parent astream.
            usage_cb = UsageAccumulator()
            cancel_event = threading.Event()

            # ---- run governance: tool-call budget, per-call timeout, guards ----
            thread = await self.api.get_thread(thread_laui, ctx.user_access_token)
            # Extra budget the user granted from a "limit reached - continue?"
            # prompt; additive on top of the agent_task's configured limits.
            extra_tool_calls = thread.limit_extra_tool_calls or 0
            extra_turns = thread.limit_extra_runs or 0
            max_tool_calls = max(
                1, int(getattr(item, "max_tool_calls", None) or 100) + extra_tool_calls
            )
            # Name the attached template/sources and their lauis, so an agent with
            # no search_catalog in its allowlist can still address them.
            attached = await prompting.attachment_context(
                ctx,
                self.api,
                [str(s) for s in thread.source_wiki_lauis],
                prompting.output_parent(item),
            )
            if attached:
                system_prompt = f"{system_prompt}\n\n{attached}"
            system_prompt = f"{system_prompt}\n\n{budget_prompt_paragraph(max_tool_calls)}"
            tool_timeout = float(
                getattr(item, "tool_timeout_seconds", None) or self.cfg.tool_timeout_seconds
            )
            base_total = thread.total_cost_usd
            ceiling = getattr(item, "cost_ceiling_thread_usd", None)
            if thread.cost_ceiling_waived:
                # User answered the cost-limit prompt with "continue" — the
                # ceiling no longer applies to this thread.
                ceiling = None

            # Pricing keys off the connection's model id, not the built client's
            # attribute — see models.model_id for why the latter isn't portable.
            # The Bedrock processing tier comes from the same place and matters
            # just as much: AWS charges Flex at half Standard, so ignoring it
            # doubles every reported figure (and trips the ceiling early).
            priced_model = model_id(connection, self.cfg)
            priced_tier = service_tier(connection)

            def _run_cost() -> float:
                return usage_cb.cost_usd(priced_model, priced_tier)

            def _abort_reason() -> str | None:
                if cancel_event.is_set():
                    return "cancelled by user"
                if ceiling and (float(base_total) + _run_cost()) >= float(ceiling):
                    return "cost ceiling reached"
                return None

            # Queue-depth mirror for the subagent steering nudge: a busy
            # subagent's tool results tell it to wrap up while user pushes are
            # waiting for the lead. Poll-updated (the ToolGuard hook is sync).
            steer = {"pending": 0}

            async def _watch_pushes() -> None:
                while True:
                    try:
                        steer["pending"] = await self.tm.pending_push_count(thread_laui)
                    except asyncio.CancelledError:
                        raise
                    except Exception:  # noqa: BLE001 — Redis blip; keep polling
                        pass
                    await asyncio.sleep(2.0)

            def _pending_note() -> str | None:
                if steer["pending"] > 0:
                    return (
                        "Note: the user just sent new instructions to the lead agent. "
                        "Wrap up your current objective promptly and return your findings "
                        "so the lead can incorporate them."
                    )
                return None

            parent_guard = ToolGuard(timeout=tool_timeout, should_abort=_abort_reason)
            sub_guard = ToolGuard(
                timeout=tool_timeout, should_abort=_abort_reason, pending_note=_pending_note
            )

            # subagent name -> the tool-call id of its in-flight delegation. Set by
            # _mirror_update when a `task` starts and cleared when it ends; read
            # here so each of a subagent's inner tool turns carries the delegation
            # instance it belongs to. Parallel delegations are always to DIFFERENT
            # subagent names (the protocol forbids two at once to the same name),
            # so this per-name lookup is unambiguous; a miss stamps None and the UI
            # falls back to splitting on subagent_start.
            active_delegation: dict[str, str] = {}

            async def on_tool_event(kind: str, name: str, payload: dict) -> None:
                # Subagents run via a blocking .ainvoke() inside the `task` tool,
                # so their tool calls never appear in the parent astream — this
                # hook is how they reach the transcript. We record only events
                # that carry a `subagent` (stamped by compile_subagents' bound
                # callback); the parent's own tools have no `subagent` and are
                # already mirrored by _mirror_update from astream, so skipping
                # them here avoids double-recording. A "call" turn records what
                # the subagent invoked; the matching "result" turn records what
                # came back, so the UI can show each result under its call.
                sub = payload.get("subagent")
                if not sub:
                    return
                delegation = active_delegation.get(sub)
                if kind == "result":
                    result = str(payload.get("result") or "")[:4000]
                    await self._append(
                        ctx,
                        Role.TOOL,
                        "result",
                        meta={
                            "kind": "tool_result",
                            "tool": name,
                            "result": result,
                            "subagent": sub,
                            "delegation": delegation,
                        },
                    )
                    return
                if kind != "call":
                    return
                args = payload.get("args") or {}
                blocked = payload.get("blocked")
                content = _tool_activity(name, args)
                if blocked:
                    content = content + " (blocked by tool policy)"
                await self._append(
                    ctx,
                    Role.TOOL,
                    content,
                    meta={
                        "kind": "tool_call",
                        "tool": name,
                        "args": args,
                        "subagent": sub,
                        "delegation": delegation,
                    },
                )

            action_ctx = ActionContext(
                agent_task_laui=ctx.agent_task_laui,
                user_laui=ctx.calling_user_laui,
                agent_name=getattr(item, "name", None),
                agent_parent_laui=getattr(item, "parent_laui", None),
                thread_laui=ctx.thread_laui,
                source_wiki_laui=thread.source_wiki_laui,
                automation_mode=getattr(item, "automation_mode", None) or "manual_confirmation",
            )
            async with AMMCPClient(
                ctx.user_access_token,
                self.cfg,
                self.api,
                str(ctx.thread_laui),
                action_ctx=action_ctx,
            ) as mcp:
                tools = await make_langchain_tools(
                    mcp,
                    grants,
                    self.api,
                    on_tool_event,
                    cfg=self.cfg,
                    guard=parent_guard,
                    user_token=ctx.user_access_token,
                    team_laui=getattr(item, "team_laui", None),
                )
                ancestry = list(ctx.ancestry) + [str(ctx.agent_task_laui)]
                subagents, sub_budgets = await compile_subagents(
                    self.api,
                    self.cfg,
                    ctx,
                    mcp,
                    subagent_refs,
                    connection,
                    on_tool_event,
                    ancestry,
                    usage_cb=usage_cb,
                    guard=sub_guard,
                )

                model = build_chat_model(connection, self.cfg, callbacks=[usage_cb])

                interrupt_on: dict[str, InterruptOnConfig] = {}
                for g in grants or []:
                    if not g.requires_approval:
                        continue
                    cfg_entry: InterruptOnConfig = {"allowed_decisions": ["approve", "reject"]}
                    if g.interrupt_when:
                        constraints = dict(g.interrupt_when)
                        cfg_entry["when"] = lambda req, _c=constraints: all(
                            req.tool_call["args"].get(k) == v for k, v in _c.items()
                        )
                    interrupt_on[g.name] = cfg_entry

                # Mid-run steering: drain queued chat pushes before every lead
                # model call and inject them as user messages (parent only — a
                # push is addressed to the lead, never a subagent).
                push_mw = PushInjectMiddleware(
                    drain=lambda: self.tm.drain_pushes(thread_laui),
                    on_injected=lambda p: self._append(ctx, Role.USER, p),
                )
                max_turns = int(getattr(item, "max_turns", None) or 50) + extra_turns
                exclude_mw = builtin_exclusion_middleware(grants, bool(subagents))
                agent = create_deep_agent(
                    model=model,
                    tools=tools,
                    system_prompt=system_prompt,
                    subagents=subagents or None,
                    interrupt_on=interrupt_on or None,
                    checkpointer=self.checkpointer,
                    # The exclusion goes LAST: it strips tools the scaffolding
                    # middleware injects, so it has to run after them.
                    middleware=[
                        push_mw,
                        *budget_middlewares(max_tool_calls),
                        *([exclude_mw] if exclude_mw else []),
                    ],
                )
                config = {
                    "configurable": {"thread_laui": thread_laui},
                    # Backstop only — the graceful ceiling is the tool-call
                    # budget middleware; hitting this is handled as a soft
                    # "out of steps" finish, never an ERROR.
                    "recursion_limit": 2 * int(max_turns) + 1,
                }

                if ctx.resume_payload is not None:
                    graph_input: Any = Command(resume=ctx.resume_payload)
                elif continue_run:
                    # Continue from the checkpoint the cost halt interrupted; if
                    # the graph had actually finished its pending work, nudge it
                    # onward with an explicit user-style message instead.
                    snapshot = await agent.aget_state(config)
                    graph_input = (
                        None
                        if snapshot.next
                        else {
                            "messages": [
                                HumanMessage(
                                    content=(
                                        "The cost limit has been lifted — continue the task from "
                                        "where you left off and finish it."
                                    )
                                )
                            ]
                        }
                    )
                else:
                    graph_input = {"messages": [HumanMessage(content=p) for p in new_prompts]}

                cost_halted = False
                graceful_limit = False

                task_calls: dict[str, str] = {}
                tool_ids: dict[str, str] = {}
                # The cancel watcher hard-cancels the in-flight consume task via
                # this ref — the between-chunk event check alone can't interrupt
                # a subagent's blocking .ainvoke() inside the `task` tool node.
                consume_ref: dict[str, Any] = {"task": None}
                watcher = asyncio.create_task(
                    self._watch_cancel(ctx, thread_laui, cancel_event, consume_ref)
                )
                push_watch = asyncio.create_task(_watch_pushes())

                async def _consume(gi: Any) -> None:
                    nonlocal cost_halted
                    async for namespace, chunk in agent.astream(
                        gi, config, stream_mode="updates", subgraphs=True
                    ):
                        if cancel_event.is_set():
                            break
                        await self._mirror_update(
                            ctx,
                            namespace,
                            chunk,
                            task_calls,
                            tool_ids,
                            sub_budgets,
                            active_delegation,
                            action_ctx,
                        )
                        if ceiling and (float(base_total) + _run_cost()) >= float(ceiling):
                            cost_halted = True
                            break

                try:
                    # Outer loop = no-lost-messages guarantee: a push that lands
                    # after the lead's last model call (so PushInjectMiddleware
                    # never saw it) is drained here and the graph re-invoked,
                    # instead of the message silently waiting for the next run.
                    while True:
                        consume = asyncio.create_task(_consume(graph_input))
                        consume_ref["task"] = consume
                        try:
                            await consume
                        except asyncio.CancelledError:
                            if not cancel_event.is_set():
                                raise  # not our cancel (worker shutdown) — propagate
                        except GraphRecursionError:
                            # Out of steps is a soft finish, not a failure — the
                            # partial answer is salvaged below.
                            graceful_limit = True
                        if cancel_event.is_set() or cost_halted or graceful_limit:
                            break
                        snapshot = await agent.aget_state(config)
                        if snapshot.next:
                            break  # paused on a HITL interrupt; pushes keep for the resume run
                        late_pushes = await self.tm.drain_pushes(thread_laui)
                        if not late_pushes:
                            break
                        for p in late_pushes:
                            await self._append(ctx, Role.USER, p)
                        graph_input = {"messages": [HumanMessage(content=p) for p in late_pushes]}
                finally:
                    watcher.cancel()
                    push_watch.cancel()
                    # awaiting a cancelled task re-raises asyncio.CancelledError,
                    # which is a BaseException (NOT Exception) since Py3.8 — so a
                    # bare `except Exception` would let it escape, crash the
                    # Celery worker child (WorkerLostError, exitcode 0), and leave
                    # the thread stuck in `running`. Suppress it explicitly.
                    for _t in (watcher, push_watch):
                        with contextlib.suppress(asyncio.CancelledError, Exception):
                            await _t

                run_cost = _run_cost()
                total = await self.tm.add_cost(thread_laui, run_cost, ctx.user_access_token)

                if cost_halted:
                    # Pause and ask instead of silently dying: the UI renders a
                    # continue/stop prompt from this turn; "continue" waives the
                    # ceiling and re-dispatches with continue_run=True.
                    await self._append(
                        ctx,
                        Role.TOOL,
                        f"cost limit reached: ${float(total):.2f} spent of the "
                        f"${float(ceiling or 0):.2f} ceiling",
                        meta={
                            "kind": "cost_limit_prompt",
                            "ceiling": float(ceiling or 0),
                            "spent": float(total),
                        },
                    )
                    await self.tm.set_state(
                        thread_laui, ThreadState.COST_HALTED, ctx.user_access_token
                    )
                    return {
                        "thread_laui": thread_laui,
                        "state": ThreadState.COST_HALTED.value,
                        "cost": total,
                    }

                if cancel_event.is_set():
                    await self.tm.set_state(
                        thread_laui, ThreadState.CANCELLED, ctx.user_access_token
                    )
                    return {
                        "thread_laui": thread_laui,
                        "state": ThreadState.CANCELLED.value,
                        "partial": True,
                    }

                if graceful_limit:
                    # Out of steps. Do NOT end the run here: the graph is parked
                    # mid-flight, usually with a tool call the model emitted but
                    # never got to execute. Ending would strand that call, and
                    # the next run's PatchToolCallsMiddleware would answer it
                    # with "was cancelled - another message came in...". Instead
                    # pause and ask, so "continue" resumes this same graph and
                    # the pending call actually runs.
                    partial_text = ""
                    with contextlib.suppress(Exception):
                        state = await agent.aget_state(config)
                        for m in reversed(state.values.get("messages", [])):
                            if isinstance(m, AIMessage) and _message_text(m):
                                partial_text = _message_text(m)
                                break
                    if partial_text:
                        await self._append(ctx, Role.ASSISTANT, partial_text)
                    await self._append(
                        ctx,
                        Role.TOOL,
                        f"step limit reached ({max_turns} turns) - continue?",
                        meta={
                            "kind": "limit_prompt",
                            "reason": "turns",
                            "limit": int(max_turns),
                            "suggested_extra": int(max_turns),
                        },
                    )
                    await self.tm.set_state(
                        thread_laui, ThreadState.LIMIT_HALTED, ctx.user_access_token
                    )
                    return {
                        "thread_laui": thread_laui,
                        "state": ThreadState.LIMIT_HALTED.value,
                        "cost": total,
                        "limit_reached": "turns",
                    }

                state = await agent.aget_state(config)
                if state.next:
                    # graph paused on a HITL interrupt: HumanInTheLoopMiddleware
                    # raises ONE interrupt per model turn carrying every tool
                    # call that needs approval (hitl_request = {action_requests,
                    # review_configs}); resume expects {"decisions": [...]} in
                    # the same order. We surface it as one pending_approvals
                    # entry per action request but resolve them together (the
                    # approve/reject endpoint applies one decision to all of
                    # them) — the common case is a single gated tool call.
                    actions: list[dict] = []
                    for task in state.tasks:
                        for itr in getattr(task, "interrupts", None) or []:
                            value = itr.value if hasattr(itr, "value") else itr
                            for ar in (value or {}).get("action_requests", []):
                                actions.append(
                                    {
                                        "tool": ar.get("name"),
                                        "args": ar.get("args"),
                                        "description": ar.get("description"),
                                    }
                                )
                    if actions:
                        await self.tm.set_pending_approvals(
                            thread_laui, actions, ctx.user_access_token
                        )
                        await self._append(
                            ctx,
                            Role.TOOL,
                            "approval required: " + ", ".join(a["tool"] for a in actions),
                            meta={"kind": "approval_request", "actions": actions},
                        )
                    await self.tm.set_state(
                        thread_laui, ThreadState.AWAITING_HANDOVER, ctx.user_access_token
                    )
                    return {
                        "thread_laui": thread_laui,
                        "state": ThreadState.AWAITING_HANDOVER.value,
                    }

                final_text = ""
                for m in reversed(state.values.get("messages", [])):
                    if isinstance(m, AIMessage) and _message_text(m):
                        final_text = _message_text(m)
                        break

                # Budget-exhausted finish: the limiter's counters are untracked
                # state (not in aget_state), so its blocked-call error
                # ToolMessages are the reliable signal that this answer was cut
                # short by the tool-call budget.
                limit_hit = any(
                    isinstance(m, ToolMessage)
                    and getattr(m, "status", None) == "error"
                    and "Tool call limit exceeded" in str(m.content or "")
                    for m in state.values.get("messages", [])
                )
                if not final_text:
                    # Never save an empty bubble — say what actually happened.
                    final_text = "I stopped without producing a reply." + (
                        " The tool-call budget ran out." if limit_hit else ""
                    )
                await self._append(
                    ctx,
                    Role.ASSISTANT,
                    final_text,
                    meta={"limit_reached": True} if limit_hit else None,
                )
                if limit_hit:
                    # The model wrapped up gracefully, but only because its tools
                    # were cut off — offer to raise the budget and carry on.
                    await self._append(
                        ctx,
                        Role.TOOL,
                        f"tool-call budget reached ({max_tool_calls} calls) - continue?",
                        meta={
                            "kind": "limit_prompt",
                            "reason": "tool_calls",
                            "limit": int(max_tool_calls),
                            "suggested_extra": int(max_tool_calls),
                        },
                    )
                    await self.tm.set_state(
                        thread_laui, ThreadState.LIMIT_HALTED, ctx.user_access_token
                    )
                    return {
                        "thread_laui": thread_laui,
                        "state": ThreadState.LIMIT_HALTED.value,
                        "text": final_text,
                        "cost": total,
                        "limit_reached": "tool_calls",
                    }
                await self.tm.set_state(thread_laui, ThreadState.SUCCESS, ctx.user_access_token)

                if new_prompts:
                    from src.core.am.celery.engine.post_turn import (
                        maybe_checkpoint,
                        remember_conversation,
                    )

                    await remember_conversation(
                        ctx,
                        item,
                        " ".join(new_prompts),
                        final_text,
                        self.api,
                        team_laui=getattr(item, "team_laui"),
                    )

                    def _run_model(conn: dict, msgs: list, _schema: Any) -> dict:
                        m = build_chat_model(conn, self.cfg, callbacks=[usage_cb])
                        resp = m.invoke(msgs)
                        content = resp.content
                        if isinstance(content, list):
                            content = "".join(
                                b.get("text", "")
                                for b in content
                                if isinstance(b, dict) and b.get("type") == "text"
                            )
                        return {"content": content or ""}

                    await maybe_checkpoint(
                        self.cfg,
                        self.memory,
                        self.api,
                        ctx,
                        item,
                        connection,
                        _run_model,
                        skills,
                        " ".join(new_prompts),
                    )
                    # Fold in whatever the memory/skill post-turn model just
                    # spent (it ran after the add_cost above).
                    post_cost = _run_cost() - run_cost
                    if post_cost > 0:
                        total = await self.tm.add_cost(
                            thread_laui, post_cost, ctx.user_access_token
                        )

                await self._redispatch_if_pushes_pending(ctx)
                return {
                    "thread_laui": thread_laui,
                    "state": ThreadState.SUCCESS.value,
                    "text": final_text,
                    "cost": total,
                }

        except Exception as e:
            reason = explain_failure(e, connection, self.cfg)
            log_error("am", "DeepAgentEngine", "run", f"thread={thread_laui} failed: {reason}")
            await self.tm.set_state(
                thread_laui, ThreadState.ERROR, ctx.user_access_token, error=reason
            )
            raise
        finally:
            heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await heartbeat_task
