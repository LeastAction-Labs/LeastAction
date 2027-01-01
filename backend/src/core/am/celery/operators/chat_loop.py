# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The agent operator chat loop.

Two paths, chosen by the agent_task's ``mcp_tools`` flag:

* **streaming chat** (no tools) — the shared four-phase shell streams ``run_model``
  through core's ``OperatorExecutor`` (instant cancel, partial-on-cancel).
* **MCP-first tool dispatch** (``mcp_tools=true``, App B.0) — AM connects to
  LeastAction's own MCP server as the calling user and runs a model↔tool loop:
  the model emits tool calls, AM executes them via the MCP client (inheriting the
  user's tool gating + Keto), feeds results back, until the model gives a final
  answer. The AM self-tools are stripped so an agent can't invoke itself.

AM owns the orchestration around either path: connection/skill resolution,
checkpoint, push drain, transcript, cost ceiling, and the per-thread cancel.
"""

import asyncio
import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bson.objectid import ObjectId
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic_mongo import PydanticObjectId

from src.core.am.celery.proxy.memory import MemoryProxy
from src.core.am.celery.proxy.thread import ThreadProxy
from src.core.am.checkpoint.repo import CheckpointRepository
from src.core.am.config import AMConfig
from src.core.am.celery.engine import prompting
from src.core.am.celery.engine.models import explain_failure
from src.core.am.celery.engine.pricing import cost_of_message, cost_of_usage
from src.core.am.mcp.client import AMMCPClient
from src.core.am.celery.schema import ActionContext, AgentRunContext
from src.core.am.celery.operators import agent_operator_shell
from src.core.am.schema import Role
from src.common.exceptions import AIError
from src.common.logger.logger import log_error, log_info
from src.core.am.skill_refinement.api_request import RefineSkillRequest
from src.core.am.thread.schema import ThreadState
from src.core.am.wiki.api_request import WikiUpdateRequest
from src.core.celery.client import APIClient
from src.core.celery.executors.operator_executor import OperatorExecutor
from src.core.celery.utils import create_module_from_codeblock, load_module


def _allowed_tools(tools: list[dict], item: Any) -> list[dict]:
    """Narrow the MCP tool set to the agent_task's ``tool_allowlist``.

    Same contract as the deep engine's ``make_langchain_tools``: a tool absent
    from the allowlist is never handed to the model, so it costs no schema
    tokens and cannot be called or hallucinated — not merely refused at call
    time. No allowlist means no limit (every agent predating the field).

    This loop used to skip the check entirely, so an agent_task's allowlist was
    enforced only on the deep-engine path: a legacy-engine agent that asked for
    four tools was handed all of them — ``delete_item`` and the cloud tools
    included.
    """
    names = prompting.grant_names(item)
    if not names:
        return tools
    return [t for t in tools if t.get("name") in names]


def _tool_activity(name: str, args: dict) -> str:
    """A short, human-readable summary of a tool call for the live activity feed."""
    try:
        a = json.dumps(args, default=str)
    except Exception:
        a = str(args)
    if len(a) > 160:
        a = a[:160] + "…"
    return f"{name} {a}"


_CHECKPOINT_FACTS_ONLY = (
    "You analyse the LATEST USER MESSAGE and return a JSON object.\n\n"
    '"rule": always null (this agent has no editable skills).\n'
    '"skill": always null.\n'
    '"facts": A list (max 5) of NEW durable facts about the USER worth remembering long-term '
    "(name, role, preferences, ongoing projects). Empty list if none.\n\n"
    'Return ONLY the JSON object, e.g. {"rule": null, "skill": null, "facts": ["Name: Sam"]}.'
)


def _checkpoint_sys(skill_menu: str) -> str:
    """End-of-turn evaluator prompt. Routes a durable update to ONE of the
    agent's editable skills (behaviour rule -> the role skill; a fact correction
    -> the matching knowledge skill) and separately captures user memory."""
    return (
        "You analyse the LATEST USER MESSAGE for anything the agent should durably learn, "
        "and return a JSON object.\n\n"
        "The agent has these editable skills (number — name — first line):\n"
        f"{skill_menu}\n\n"
        '"rule": Set this when the user gave a STANDING instruction about how to behave '
        '("from now on", "always", "never", "going forward", "permanent rule") OR a durable '
        "correction/addition to the knowledge in one of the skills above (a changed row count, a new "
        "column, a new pipeline step, a policy). Make it a concise imperative/statement to add to that "
        'skill (e.g. "Always include the task laui in answers" or "students table has exactly 25 rows"). '
        "A one-off request for just this turn is NOT a rule. Otherwise null.\n\n"
        '"skill": the NUMBER of the skill above this update belongs to — the behaviour/role skill for a '
        'behaviour rule, the matching knowledge skill for a fact correction. null if "rule" is null or '
        "none clearly fit.\n\n"
        '"facts": up to 5 NEW durable facts about the USER (name, role, preferences) — NOT skill updates, '
        "NOT the rule. [] if none.\n\n"
        'Return ONLY the JSON object, e.g. {"rule": "students table has exactly 25 rows", "skill": 2, "facts": []}.'
    )


class _ShellTask:
    """Minimal task object for ``OperatorExecutor`` (streaming path)."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data
        self.operator_laui = data.get("operator_laui")

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._data


class AgentChatLoop:
    def __init__(
        self,
        api_client: APIClient,
        thread_manager: ThreadProxy,
        checkpoint_store: CheckpointRepository,
        am_config: AMConfig,
    ) -> None:
        self.api = api_client
        self.tm = thread_manager
        self.ckpt = checkpoint_store
        self.cfg = am_config
        self.memory = MemoryProxy(am_config, api_client)

    async def _append(
        self,
        ctx: AgentRunContext,
        role: Role,
        content: str,
        cost: float = 0.0,
        meta: dict | None = None,
    ):
        return await self.tm.append_turn(
            role=role,
            content=content,
            meta=meta,
            thread_laui=ObjectId(ctx.thread_laui),
            cost_usd=cost,
            auth_token=ctx.user_access_token,
        )

    async def _resolve_connection(self, ctx: AgentRunContext, item: Any) -> dict:
        conn_laui = getattr(item, "connection_laui", None)
        if not conn_laui:
            return {}
        conn_item = await self.api.get_item(ctx.user_access_token, str(conn_laui), ctx.session_id)
        return getattr(conn_item, "content", None) or {}

    async def _watch_cancel(
        self, ctx: AgentRunContext, thread_laui: str, cancel_event: threading.Event
    ) -> None:
        try:
            await self.tm.wait_cancelled(
                ObjectId(thread_laui), ctx.user_access_token, self.cfg.cancel_poll_interval
            )
            cancel_event.set()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log_error("am", "AgentChatLoop", "_watch_cancel", f"thread={thread_laui}: {e}")

    async def _heartbeat_loop(
        self, ctx: AgentRunContext, thread_laui: PydanticObjectId, interval: float = 15.0
    ) -> None:
        """Liveness beacon while this worker owns the run — so a long turn (e.g. one
        that calls a slow tool) is not falsely reconciled to
        ERROR as a stale thread. Mirrors the deep engine's heartbeat."""
        while True:
            try:
                await self.tm.heartbeat(thread_laui, ctx.user_access_token)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log_error("am", "AgentChatLoop", "_heartbeat_loop", f"thread={thread_laui}: {e}")
            await asyncio.sleep(interval)

    # ---- medium-term memory (§5) ----

    async def _retrieve_memory_context(self, ctx: AgentRunContext, item: Any) -> str:
        """The agent's catalog-backed memories (ai/memory), for the system prompt."""
        try:
            mems = await self.memory.retrieve(
                ctx.user_access_token,
                str(ctx.agent_task_laui),
                getattr(item, "parent_laui", None),  # the agent's folder — skips a re-fetch
                limit=8,
            )
        except Exception as e:
            log_error("am", "AgentChatLoop", "_retrieve_memory", f"{e}")
            return ""
        return "\n".join(f"- {m.get('content', '')}" for m in mems if m.get("content"))

    @staticmethod
    def _call_extract(run_model: Any, connection: dict, msgs: list) -> str:
        # 3 args (no tools) so it works for both old 3-arg and new 4-arg run_model.
        out = run_model(connection, msgs, None)
        if isinstance(out, dict):
            return out.get("content", "") or ""
        if hasattr(out, "__iter__"):
            return "".join(str(x) for x in out)
        return str(out)

    @staticmethod
    def _parse_json(text: str) -> dict:
        t = (text or "").strip()
        if t.startswith("```"):
            t = t.strip("`")
            if t[:4].lower() == "json":
                t = t[4:]
        i, j = t.find("{"), t.rfind("}")
        if 0 <= i < j:
            t = t[i : j + 1]
        try:
            d = json.loads(t)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    async def _maybe_checkpoint(
        self,
        ctx: AgentRunContext,
        item: Any,
        connection: dict,
        codeblock: dict,
        skills: list[dict],
        user_text: str,
        assistant_text: str,
        refined: set[str] | None = None,
    ) -> None:
        """End-of-turn net (§5.5 / §6): one cheap model call → durable user facts
        (memory) + an optional skill update *routed to the right skill*. The agent
        may already have called ``refine_skill`` in-turn; this is the deterministic
        catch for anything it missed. Both go through the same mode-gated policy
        (``am_refine.refine_skill``), which is idempotent — a duplicate is a no-op."""
        if not getattr(item, "auto_memory_enabled", True) or not codeblock:
            return
        ut = (user_text or "").strip()
        if len(ut.split()) < 8 or re.match(r"^(yes|no|ok|run it|cancel|stop|sure)\.?$", ut, re.I):
            return
        try:
            run_model, files = self._load_run_model(codeblock, ctx.session_id)
        except Exception:
            return
        # If the agent already refined a skill this turn, it was paying attention
        # (and routes with full context) — trust it and skip the net's rule branch
        # entirely (still capture user memory). The net only proposes skill changes
        # on turns where the agent stayed silent, which is where its cheaper routing
        # is least likely to misfire into the wrong (esp. auto) skill.
        refined = refined or set()
        editable = [] if refined else [s for s in skills if s.get("learning_mode") != "locked"]
        try:
            if editable:
                menu = "\n".join(
                    f"{i + 1}. {s.get('name') or s['laui']} — "
                    + (
                        (s.get("content") or "").strip().splitlines()[0][:120]
                        if (s.get("content") or "").strip()
                        else "(empty)"
                    )
                    for i, s in enumerate(editable)
                )
                sys_prompt = _checkpoint_sys(menu)
            else:
                sys_prompt = _CHECKPOINT_FACTS_ONLY
            msgs = [
                SystemMessage(content=sys_prompt),
                # Detection is about what the USER asked for — independent of whether
                # the assistant complied in the moment. So evaluate the user msg alone.
                HumanMessage(content=f"Latest user message:\n{user_text}\n\nJSON:"),
            ]
            text = await asyncio.to_thread(self._call_extract, run_model, connection, msgs)
            data = self._parse_json(text)

            facts = [str(f).strip() for f in (data.get("facts") or []) if str(f).strip()][:5]
            for f in facts:
                await self.memory.write(
                    ctx.user_access_token,
                    str(ctx.agent_task_laui),
                    f,
                    getattr(item, "parent_laui", None),  # the agent's folder
                    sector="semantic",
                    thread_laui=str(ctx.thread_laui),
                    source_session_id=ctx.session_id,
                )

            rule = data.get("rule")
            if (
                isinstance(rule, str)
                and rule.strip()
                and rule.strip().lower() not in ("none", "null")
                and editable
            ):
                # route to the model-chosen skill (1-based index), else first editable.
                target = None
                sidx = data.get("skill")
                if isinstance(sidx, (int, float)) and not isinstance(sidx, bool):
                    n = int(sidx)
                    if 1 <= n <= len(editable):
                        target = editable[n - 1]
                if target is None:
                    target = editable[0]
                res = await self.api.refine_skill(
                    RefineSkillRequest(
                        skill_laui=ObjectId(target["laui"]),
                        section_to="- " + rule.strip(),
                        reason=user_text,
                        source_session_id=ctx.session_id,
                        source_agent_task_laui=ctx.agent_task_laui,
                    ),
                    ctx.user_access_token,
                )
                log_info(
                    "am",
                    "AgentChatLoop",
                    "refinement",
                    f"thread={ctx.thread_laui} net skill={target['laui']} -> {res.get('status')}",
                )
            if facts:
                log_info(
                    "am",
                    "AgentChatLoop",
                    "memory",
                    f"thread={ctx.thread_laui} wrote {len(facts)} memories",
                )
        except Exception as e:
            log_error("am", "AgentChatLoop", "_maybe_checkpoint", f"{e}")
        finally:
            for f in files:
                try:
                    f.unlink(missing_ok=True)
                except Exception:
                    pass

    # ---- model execution: two paths ----

    @staticmethod
    def _build_lc_messages(system_prompt: str, history: list[dict]) -> list:
        msgs: list = []
        if system_prompt:
            msgs.append(SystemMessage(content=system_prompt))
        for m in history:
            if m.get("role") == "assistant":
                msgs.append(AIMessage(content=m.get("content", "")))
            else:
                msgs.append(HumanMessage(content=m.get("content", "")))
        return msgs

    def _load_run_model(self, codeblock: dict, session_id: str | None):
        files = create_module_from_codeblock(
            codeblock, Path(self.cfg.operators_dir), str(session_id or "")
        )
        module = load_module(files[0])
        if not hasattr(module, "run_model") or not callable(module.run_model):
            for f in files:
                try:
                    f.unlink(missing_ok=True)
                except Exception:
                    pass
            raise AIError("agent_task codeblock is missing run_model().", {})
        return module.run_model, files

    async def _run_streaming(
        self,
        ctx: AgentRunContext,
        connection: dict,
        system_prompt: str,
        messages: list[dict],
        codeblock: dict,
        cancel_event: threading.Event,
    ) -> tuple[str, str, float]:
        task_obj = _ShellTask(
            {
                "connection": connection,
                "system_prompt": system_prompt,
                "history": messages,
                "prompt": "",
                "codeblock": codeblock,
                "operators_dir": str(self.cfg.operators_dir),
                "last_run_session_id": ctx.session_id,
                "cancel_event": cancel_event,
            }
        )
        executor = OperatorExecutor(agent_operator_shell, task_obj)
        executor.validate()
        executor.initialize()
        run_result = await asyncio.to_thread(executor.run)
        executor.check_completion()
        executor.finish()
        if isinstance(run_result, dict) and run_result.get("status") == "failed":
            raise AIError(
                run_result.get("error", "agent run failed"),
                {"agent_task_laui": ctx.agent_task_laui},
            )
        status = run_result.get("status", "success") if isinstance(run_result, dict) else "success"
        output = run_result.get("output") or {} if isinstance(run_result, dict) else {}
        text = output.get("reply", "")
        cost = cost_of_usage(
            connection.get("model", self.cfg.default_model), output.get("usage") or {}
        )
        return text, status, cost

    async def _link_wiki_thread(self, ctx: AgentRunContext, wiki_laui: str) -> None:
        """Stamp ``thread_laui`` + ``assigned_agent_laui`` on a doc_wiki the agent
        just wrote to, so the Scroll feed can reopen this conversation. Best-effort —
        a failure must not break the run."""
        try:
            await self.api.wiki_update(
                WikiUpdateRequest(
                    wiki_laui=ObjectId(wiki_laui),
                    thread_laui=ctx.thread_laui,
                    assigned_agent_laui=ctx.agent_task_laui,
                ),
                ctx.user_access_token,
            )
        except Exception as e:
            log_error("am", "AgentChatLoop", "_link_wiki_thread", f"{wiki_laui}: {e}")

    async def _run_tool_loop(
        self,
        ctx: AgentRunContext,
        connection: dict,
        system_prompt: str,
        messages: list[dict],
        codeblock: dict,
        cancel_event: threading.Event,
        refined: set[str],
        item: Any = None,
    ) -> tuple[str, str, float]:
        if not codeblock:
            raise AIError("agent_task has no run_model codeblock to run.", {})
        model_id = connection.get("model", self.cfg.default_model)
        cost = 0.0
        thread = await self.tm.get_thread(ObjectId(ctx.thread_laui), ctx.user_access_token)
        action_ctx = ActionContext(
            agent_task_laui=ctx.agent_task_laui,
            user_laui=ctx.calling_user_laui,
            agent_name=getattr(item, "name", None),
            agent_parent_laui=getattr(item, "parent_laui", None),
            thread_laui=ctx.thread_laui,
            source_wiki_laui=thread.source_wiki_laui,
            automation_mode=getattr(item, "automation_mode", None) or "manual_confirmation",
        )

        def _add_cost(raw: Any) -> None:
            nonlocal cost
            cost += cost_of_message(raw, model_id)

        run_model, files = self._load_run_model(codeblock, ctx.session_id)
        try:
            async with AMMCPClient(
                ctx.user_access_token,
                self.cfg,
                self.api,
                str(ctx.thread_laui),
                action_ctx=action_ctx,
            ) as mcp:
                tools = _allowed_tools(await mcp.tools_for_model(), item)
                log_info(
                    "am", "AgentChatLoop", "tools", f"thread={ctx.thread_laui} tools={len(tools)}"
                )
                lc = self._build_lc_messages(system_prompt, messages)
                text = ""
                for _round in range(self.cfg.max_tool_rounds):
                    if cancel_event.is_set():
                        return text, "cancelled", cost
                    result = await asyncio.to_thread(run_model, connection, lc, None, tools)
                    if not isinstance(result, dict):  # a generator slipped through; consume as text
                        text = (
                            "".join(str(x) for x in result)
                            if hasattr(result, "__iter__")
                            else str(result)
                        )
                        return text, "success", cost
                    _add_cost(result.get("raw"))
                    tool_calls = result.get("tool_calls") or []
                    if not tool_calls:
                        return result.get("content") or "", "success", cost
                    lc.append(result.get("raw"))  # the assistant tool-call turn
                    action_ctx.reason = (result.get("content") or "").strip() or None
                    for tc in tool_calls:
                        if cancel_event.is_set():
                            return text, "cancelled", cost
                        name, args = tc.get("name", ""), tc.get("args") or {}
                        # remember which skills the agent refined itself, so the
                        # end-of-turn net doesn't re-apply the same change.
                        if name == "refine_skill" and args.get("skill_laui"):
                            refined.add(str(args["skill_laui"]))
                        # surface what the agent is doing as a live activity turn —
                        # persisted before the call so a poll mid-run shows it (and
                        # the user can Stop). Display-only; not part of model context.
                        await self._append(
                            ctx,
                            Role.TOOL,
                            _tool_activity(name, args),
                            meta={"kind": "tool_call", "tool": name, "args": args},
                        )
                        out = await mcp.call(name, args)
                        # ...and what came back, as the collapsible row the UI
                        # renders under the call (same contract as deep_engine).
                        await self._append(
                            ctx,
                            Role.TOOL,
                            "result",
                            meta={
                                "kind": "tool_result",
                                "tool": name,
                                "result": str(out or "")[:4000],
                            },
                        )
                        lc.append(ToolMessage(content=out, tool_call_id=tc.get("id") or name))
                        # auto-link the doc_wiki card to this run, so the Scroll feed
                        # can reopen the conversation regardless of how it was triggered
                        # (UI Execute or programmatic). The agent can't know its own
                        # thread, so we stamp it from the run context.
                        # a step report comes from that step's own execution run — keep the
                        # card pointed at its drafting thread (where revisions happen)
                        if name == "update_wiki" and args.get("wiki_laui") and not args.get("step"):
                            await self._link_wiki_thread(ctx, str(args["wiki_laui"]))
                return (text or "I reached the tool-call limit before finishing."), "success", cost
        finally:
            for f in files:
                try:
                    f.unlink(missing_ok=True)
                except Exception:
                    pass

    async def run(self, ctx: AgentRunContext) -> dict:
        tm = self.tm
        thread_laui = ctx.thread_laui

        if await self.tm.is_cancelled(thread_laui, ctx.user_access_token):
            await tm.set_state(thread_laui, ThreadState.CANCELLED, ctx.user_access_token)
            return {"thread_laui": thread_laui, "state": ThreadState.CANCELLED.value}

        await tm.set_state(thread_laui, ThreadState.RUNNING, ctx.user_access_token)
        log_info(
            "am", "AgentChatLoop", "run", f"start thread={thread_laui} task={ctx.agent_task_laui}"
        )
        # Beat the thread's liveness clock every 15s so a long turn (a slow tool call
        # or a long model call) isn't mistaken for a dead worker and abandoned.
        heartbeat_task = asyncio.create_task(self._heartbeat_loop(ctx, thread_laui))

        connection = None  # for explain_failure, if the run fails before it is resolved
        try:
            item = await self.api.get_item(
                ctx.user_access_token, str(ctx.agent_task_laui), ctx.session_id
            )
            codeblock = getattr(item, "codeblock", None) or {}
            connection = await self._resolve_connection(ctx, item)
            # gather the agent's skills (primary skill_laui + the ordered skill_lauis
            # list, de-duped) and concatenate their catalog content — the source of
            # truth. Human edits + approved refinements update those catalog items.
            skill_lauis: list[str] = []
            primary = getattr(item, "skill_laui", None)
            if primary:
                skill_lauis.append(str(primary))
            for sl in getattr(item, "skill_lauis", None) or []:
                if sl and str(sl) not in skill_lauis:
                    skill_lauis.append(str(sl))
            # skills attached as catalog children of the agent (the child-linked model)
            for child in await self.api.list_children(
                ctx.user_access_token, str(ctx.agent_task_laui), "skill"
            ):
                cl = child.get("laui")
                if cl and str(cl) not in skill_lauis:
                    skill_lauis.append(str(cl))

            skills: list[dict] = []  # {laui, content, learning_mode}
            for sl in skill_lauis:
                try:
                    sk = await self.api.get_item(ctx.user_access_token, sl, ctx.session_id)
                except Exception:
                    continue
                skills.append(
                    {
                        "laui": sl,
                        "name": getattr(sk, "name", "") or sl,
                        "content": getattr(sk, "content", "") or "",
                        "learning_mode": getattr(sk, "learning_mode", None) or "suggest",
                    }
                )
            # Pin what this run is actually running on onto the thread, so the UI can
            # show per-conversation skills instead of the agent's current config.
            await tm.set_skill_lauis(
                thread_laui, [ObjectId(s["laui"]) for s in skills], ctx.user_access_token
            )
            skill_content = "\n\n".join(s["content"] for s in skills if s["content"])

            now_line = (
                f"[Current date and time] {datetime.now(UTC).isoformat(timespec='seconds')} "
                "(UTC). If you need today's or yesterday's date in the account's own "
                "timezone — logging a symptom's onset, for one — convert from this "
                "instant using the account's `display_timezone`, never from memory or "
                "assumption."
            )
            system_prompt = f"{skill_content}\n\n{now_line}" if skill_content else now_line

            # tell a tool-using agent it can refine its own (non-locked) skills in
            # the moment via refine_skill — the mode-gate is enforced server-side.
            editable = [s for s in skills if s["learning_mode"] != "locked"]
            if getattr(item, "mcp_tools", False) and editable:
                directory = "\n".join(
                    f"- {s['laui']} — {s['name']} (mode: {s['learning_mode']})" for s in editable
                )
                system_prompt = (
                    system_prompt
                    + "\n\n[Refining your own skills]\n"
                    + "When the user gives a STANDING rule about how you should behave, or a durable "
                    + "correction/addition to your knowledge, call refine_skill(skill_laui, section_to, "
                    + "reason) on the matching skill below — in addition to answering. Do NOT use it for "
                    + "one-off requests. Your editable skills:\n"
                    + directory
                ).strip()

            # Name the attached template/sources and their lauis. Without this an
            # agent whose allowlist has no search_catalog cannot address anything.
            attached = await prompting.attachment_context(
                ctx,
                self.api,
                [
                    str(s)
                    for s in (
                        await tm.get_thread(thread_laui, ctx.user_access_token)
                    ).source_wiki_lauis
                ],
                prompting.output_parent(item),
            )
            if attached:
                system_prompt = (system_prompt + "\n\n" + attached).strip()

            # --- inject medium-term memory (§5.4) ---
            if getattr(item, "auto_memory_enabled", True):
                mem_ctx = await self._retrieve_memory_context(ctx, item)
                if mem_ctx:
                    system_prompt = (
                        system_prompt + "\n\n[Remembered about the user/context]\n" + mem_ctx
                    ).strip()

            state = await self.ckpt.load_latest(str(thread_laui)) or {"messages": []}
            messages: list[dict] = list(state.get("messages", []))

            new_prompts: list[str] = []
            if ctx.prompt:
                new_prompts.append(ctx.prompt)
            new_prompts.extend(await tm.drain_pushes(thread_laui))
            for p in new_prompts:
                messages.append({"role": "user", "content": p})
                await self._append(ctx, Role.USER, p)

            if not messages:
                await tm.set_state(thread_laui, ThreadState.IDLE, ctx.user_access_token)
                return {"thread_laui": thread_laui, "state": ThreadState.IDLE.value}

            # --- run one turn (tool loop or streaming), with the per-thread cancel ---
            cancel_event = threading.Event()
            refined: set[str] = set()  # skills the agent refined in-turn (net skips them)
            watcher = asyncio.create_task(self._watch_cancel(ctx, str(thread_laui), cancel_event))
            try:
                if getattr(item, "mcp_tools", False):
                    text, status, cost = await self._run_tool_loop(
                        ctx,
                        connection,
                        system_prompt,
                        messages,
                        codeblock,
                        cancel_event,
                        refined,
                        item,
                    )
                else:
                    text, status, cost = await self._run_streaming(
                        ctx, connection, system_prompt, messages, codeblock, cancel_event
                    )
            finally:
                watcher.cancel()
                try:
                    await watcher
                except asyncio.CancelledError:
                    pass

            # --- persist assistant turn (full or partial-on-cancel) + checkpoint ---
            messages.append({"role": "assistant", "content": text})
            idx = await self._append(ctx, Role.ASSISTANT, text, cost)
            window = self.cfg.checkpoint_window_turns * 2
            await self.ckpt.create_checkpoint(
                str(thread_laui), idx, {"messages": messages[-window:]}
            )
            total = await tm.add_cost(thread_laui, cost, ctx.user_access_token)

            if status == "cancelled":
                await tm.set_state(thread_laui, ThreadState.CANCELLED, ctx.user_access_token)
                return {
                    "thread_laui": thread_laui,
                    "state": ThreadState.CANCELLED.value,
                    "text": text,
                    "partial": True,
                }

            ceiling = getattr(item, "cost_ceiling_thread_usd", None)
            if ceiling and total >= float(ceiling):
                await tm.set_state(thread_laui, ThreadState.COST_HALTED, ctx.user_access_token)
                return {
                    "thread_laui": thread_laui,
                    "state": ThreadState.COST_HALTED.value,
                    "cost": total,
                }

            await tm.set_state(thread_laui, ThreadState.SUCCESS, ctx.user_access_token)
            from src.core.am.celery.engine.post_turn import remember_conversation

            await remember_conversation(
                ctx,
                item,
                " ".join(new_prompts),
                text,
                self.api,
                team_laui=getattr(item, "team_laui"),
            )
            # --- end-of-turn checkpoint: memory facts + optional skill refinement (§5.5/§6) ---
            await self._maybe_checkpoint(
                ctx, item, connection, codeblock, skills, " ".join(new_prompts), text, refined
            )
            return {
                "thread_laui": thread_laui,
                "state": ThreadState.SUCCESS.value,
                "text": text,
                "cost": total,
            }

        except Exception as e:
            # Store why on the thread, as the deep engine does: "error" alone made a
            # keyless connection look the same as a network blip.
            reason = explain_failure(e, connection, self.cfg)
            log_error("am", "AgentChatLoop", "run", f"thread={thread_laui} failed: {reason}")
            await tm.set_state(thread_laui, ThreadState.ERROR, ctx.user_access_token, error=reason)
            raise
        finally:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
