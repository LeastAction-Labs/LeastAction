# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Thread lifecycle, transcript retention, push transport, and cancellation.

State of record lives in Mongo (``am_threads`` + ``am_transcripts``); Redis
carries only the push transport and the cancel signal, so a Redis outage never
loses a thread's turn state (``agent_design.md`` §4).
"""

import runpy
import time
from pathlib import Path
from typing import Any
import uuid
from bson.objectid import ObjectId
from fastapi import HTTPException
import redis.asyncio as aioredis
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.user_context import get_user_laui
from src.core.am.api_request import (
    AgentProvider,
    CreateAgentTaskRequest,
    Decision,
    PushRequest,
    PushResponse,
    RunAgentTaskRequest,
    RunAgentTaskResponse,
)
from src.common.exceptions import InvalidArgumentError, NotFoundError
from src.core.catalog.api_request import BaseCreateItemRequest, SearchItemsFilter, SearchRequest
from src.core.am.celery.client import dispatch_agent_run
from src.core.am.celery.schema import AgentRunContext
from src.core.am.config import (
    CANCEL_CHANNEL_PREFIX,
    PUSH_STREAM_PREFIX,
    AMConfig,
)
from src.common.logger.logger import log_error, log_info
from src.common.secrets import get_secret
from src.core.am.schema import Turn
from src.core.am.thread.schema import LIVE_STATES, CreateThread, ThreadState, UpdateThread
from src.core.am.thread.service import ThreadService
from src.core.am.transcript.schema import Role
from src.core.am.wiki.api_request import WikiStepApproveRequest
from src.core.am.wiki.service import WikiService
from src.core.api.utils import convert_objectid_to_str
from src.core.catalog.orchestrator import ItemOrchestrator
from src.core.task.celery_orchestrator import CeleryOrchestrator


class AgentManager:
    def __init__(
        self,
        thread_service: ThreadService,
        wiki_service: WikiService,
        item_orchestrator: ItemOrchestrator,
        celery_orchestrator: CeleryOrchestrator,
    ) -> None:
        self.redis: Any = aioredis.from_url(get_secret("REDIS_URL"), decode_responses=True)
        self.am_config = AMConfig()
        self.thread_service = thread_service
        self.wiki_service = wiki_service
        self.item_orchestrator = item_orchestrator
        self.celery_orchestrator = celery_orchestrator

    async def get_access_token(self, user_laui: str) -> str:
        return await self.celery_orchestrator.generate_access_token(user_laui)

    # ---- push transport (Redis) ----
    async def publish_push(self, thread_laui: PydanticObjectId, prompt: str) -> None:
        await self.redis.xadd(
            f"{PUSH_STREAM_PREFIX}{str(thread_laui)}", {"prompt": prompt, "ts": str(time.time())}
        )
        log_info("am", "ThreadManager", "publish_push", f"push -> {str(thread_laui)}")

    async def drain_pushes(self, thread_laui: PydanticObjectId) -> list[str]:
        """Read and remove any pending pushes for a thread (top-of-turn check,
        and PushInjectMiddleware's per-model-call drain during a deep run)."""
        r = self.redis
        key = f"{PUSH_STREAM_PREFIX}{str(thread_laui)}"
        entries = await r.xrange(key)
        if not entries:
            return []
        prompts = [fields.get("prompt", "") for _id, fields in entries]
        await r.delete(key)
        return [p for p in prompts if p]

    async def pending_push_count(self, thread_laui: PydanticObjectId) -> int:
        """Non-destructive queue-depth peek — the steering nudge for busy
        subagents reads this; only ``drain_pushes`` (parent) consumes."""
        r = self.redis
        return int(await r.xlen(f"{PUSH_STREAM_PREFIX}{str(thread_laui)}") or 0)

    async def wait_cancelled(
        self, thread_laui: PydanticObjectId, poll_interval: float = 0.5
    ) -> None:
        """Return as soon as this thread is cancelled — via the Redis cancel
        channel (instant) or a Mongo ``cancel_requested`` poll (fallback). The
        caller runs this as a task and cancels it when the turn finishes; the
        streaming shell checks the resulting ``cancel_event`` between chunks."""

        async def is_cancelled() -> bool:
            return getattr(
                (await self.thread_service.thread_repo.get_thread(thread_laui, ["is_cancelled"])),
                "is_cancelled",
                False,
            )

        channel = f"{CANCEL_CHANNEL_PREFIX}{str(thread_laui)}"
        pubsub = self.redis().pubsub()
        await pubsub.subscribe(channel)
        try:
            if await is_cancelled():  # raced ahead of subscribe
                return
            while True:
                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=poll_interval
                )
                if msg is not None:
                    return  # cancel published on the channel (instant)
                if await is_cancelled():
                    return  # poll fallback (missed message / Redis blip)
        finally:
            try:
                await pubsub.unsubscribe(channel)
                aclose = getattr(pubsub, "aclose", None) or getattr(pubsub, "close", None)
                if aclose:
                    res = aclose()
                    if hasattr(res, "__await__"):
                        await res
            except Exception:
                pass

    # The bundled Claude agent_task template: its run_model codeblock is the only
    # per-provider part of an agent (setup's Data Desk agents use the same one).
    _CLAUDE_AGENT_TEMPLATE = (
        Path(__file__).resolve().parents[3]
        / "onboarding_setup"
        / "ai"
        / "agent_task"
        / "Anthropic"
        / "ClaudeAgent.py"
    )

    async def create_agent_task(self, request: CreateAgentTaskRequest) -> dict:
        """Create an agent in a team (the Agent Explorer "Create agent" dialog), on the
        workspace's Claude connection, with the standard budgets."""
        if request.provider != AgentProvider.ANTHROPIC:
            raise InvalidArgumentError(
                message="Unsupported provider",
                detail=f"provider {request.provider} is not implemented",
            )
        team = await self.item_orchestrator.catalog_service.find_item(request.team_laui)
        connections = (
            await self.item_orchestrator.search(
                SearchRequest(item_filter=SearchItemsFilter(item_type="connection.anthropic"))
            )
        ).items
        if not connections:
            raise NotFoundError(
                message="No Claude connection",
                detail="Add a connection.anthropic item (e.g. ClaudeApi) before creating an agent.",
            )
        preferred = next(
            (c for c in connections if getattr(c, "name", None) == "ClaudeApi"), connections[0]
        )
        template = runpy.run_path(str(self._CLAUDE_AGENT_TEMPLATE))
        created = await self.item_orchestrator.create_item(
            BaseCreateItemRequest(
                item_type="agent_task",
                name=request.name,
                description=request.description,
                skill_laui=request.skill_laui,
                skill_lauis=request.skill_lauis,
                parent_laui=str(request.team_laui),
                project_laui=team.project_laui,
                account_laui=team.account_laui,
                inherit=not request.individual,
                connection_laui=str(preferred.laui),
                mcp_tools=True,
                max_turns=50,
                max_wall_seconds=1800,
                max_total_wall_seconds=36000,
                idle_timeout_seconds=1800,
                push_rate_limit_per_min=6,
                codeblock=template["codeblock"],
                bashblock=template["bashblock"],
            )
        )
        return {"task_laui": str(created.item_laui), "item_laui": str(created.item_laui)}

    async def run_agent_task(self, request: RunAgentTaskRequest):
        thread_laui = request.thread_laui
        thread_upsert = False

        if not thread_laui:
            thread_laui = await self.thread_service.create_thread(
                thread=CreateThread(
                    **request.model_dump(), calling_user_laui=ObjectId(get_user_laui())
                )
            )
            thread_upsert = True

        agent_run_dict = request.model_dump()
        agent_run_dict.update(
            {
                "thread_laui": thread_laui,
                "session_id": uuid.uuid4().hex,
                "calling_user_laui": ObjectId(get_user_laui()),
                "user_access_token": await self.get_access_token(get_user_laui()),
            }
        )

        agent_run_context = AgentRunContext(**agent_run_dict)

        thread_state = ThreadState.SCHEDULED

        # thread not created has to be updated because thread_laui was passed in the request
        if not thread_upsert:
            thread_state = await self._handle_thread_update_for_agent_run(
                thread_laui, request, agent_run_context
            )

        if thread_state != ThreadState.SCHEDULED:
            return RunAgentTaskResponse(thread_laui=thread_laui, state=thread_state)

        task_id = dispatch_agent_run(convert_objectid_to_str(agent_run_context.model_dump()))

        return RunAgentTaskResponse(
            thread_laui=thread_laui,
            session_id=agent_run_context.session_id,
            state=ThreadState.SCHEDULED,
            celery_task_id=task_id,
        )

    async def _handle_thread_update_for_agent_run(
        self,
        thread_laui: PydanticObjectId,
        request: RunAgentTaskRequest,
        agent_run_context: AgentRunContext,
    ) -> ThreadState:
        # updates thread / appends turn and returns the new state of the thread
        thread_update = UpdateThread(
            laui=thread_laui, state=ThreadState.SCHEDULED, **request.model_dump(exclude_unset=True)
        )
        turn = Turn(content="", role=Role.TOOL, meta={})

        async def _fill_thread_update_and_turn():
            thread = await self.thread_service.get_thread(thread_laui)
            request.verify_decision_fields(thread)
            turn_meta_data = {}
            cost_decision, approval_decision, limit_decision = (
                request.cost_decision,
                request.approval_decision,
                request.limit_decision,
            )
            if approval_decision:
                agent_run_context.resume_payload = {
                    "decisions": [
                        {"type": str(request.approval_decision), "message": request.message}
                        for _ in thread.pending_approvals
                    ]
                }
                turn.content += f" approval decision: {approval_decision};"
                turn_meta_data = {"approval decision": approval_decision}
                thread_update.pending_approvals = []
            if cost_decision:
                turn.content += (
                    "cost limit waived - continuing"
                    if cost_decision == Decision.APPROVE
                    else "stopped at the cost limit"
                )
                turn_meta_data = {"cost decision": cost_decision}
                if cost_decision == Decision.REJECT:
                    thread_update.state = ThreadState.CANCELLED
                else:
                    agent_run_context.continue_run = True
                    thread_update.cost_ceiling_waived = True
            if limit_decision:
                extra_turns, extra_tool_calls = request.extra_turns, request.extra_tool_calls
                turn.content += (
                    f"limit raised by extra turns: {extra_turns}, extra calls: {extra_tool_calls}"
                    if limit_decision == Decision.APPROVE
                    else "stopped at the run limit"
                )
                turn_meta_data = {
                    "limit_decision": limit_decision,
                    "extra_turns": extra_turns,
                    "extra_tool_calls": extra_tool_calls,
                }
                if limit_decision == Decision.REJECT:
                    thread_update.state = ThreadState.SUCCESS
                else:
                    thread_update.limit_extra_runs = extra_turns
                    thread_update.limit_extra_tool_calls = extra_tool_calls
                    agent_run_context.continue_run = True
            turn.meta = turn_meta_data

        if request.decision_field_passed:
            await _fill_thread_update_and_turn()
            await self.thread_service.append_turn(turn, thread_update)

        else:
            await self.thread_service.update_thread(thread_update)

        return thread_update.state or ThreadState.SCHEDULED

    async def push_to_thread(self, request: PushRequest) -> PushResponse:
        await self.publish_push(request.thread_laui, request.prompt)
        await self.thread_service.update_thread(thread=UpdateThread(laui=request.thread_laui))

        thread = await self.thread_service.get_thread(request.thread_laui)
        state = thread.state
        if state in LIVE_STATES or state == ThreadState.AWAITING_HANDOVER:
            return PushResponse(thread_laui=request.thread_laui, pushed=True, dispatched=False)

        session_id = uuid.uuid4().hex
        worker_token = await self.get_access_token(get_user_laui())
        ctx = AgentRunContext(
            agent_task_laui=thread.agent_task_laui,
            thread_laui=request.thread_laui,
            session_id=session_id,
            calling_user_laui=ObjectId(get_user_laui()),
            user_access_token=worker_token,
        )
        await self.thread_service.update_thread(
            thread=UpdateThread(laui=ObjectId(thread.laui), state=ThreadState.SCHEDULED)
        )
        task_id = dispatch_agent_run(convert_objectid_to_str(ctx.model_dump()))
        log_info(
            "am", "agent_task_router", "push", f"thread={thread.laui} dispatched task={task_id}"
        )

        return PushResponse(thread_laui=request.thread_laui, pushed=True, dispatched=True)

    async def wiki_step_approve_endpoint(
        self, body: WikiStepApproveRequest, wiki_laui: PydanticObjectId, step_id: str
    ):
        _TERMINAL_STATES = {
            ThreadState.SUCCESS,
            ThreadState.ERROR,
            ThreadState.CANCELLED,
            ThreadState.IDLE,
        }
        if body.thread_laui:
            t = await self.thread_service.get_thread(ObjectId(body.thread_laui))
            if t.state not in _TERMINAL_STATES:
                raise HTTPException(
                    status_code=409,
                    detail="the agent is still working — approve when it has finished",
                )
        # a step left `running` by a run that ended without reporting may be re-approved
        thread_terminal = False
        card = (await self.item_orchestrator.catalog_service.find_item(wiki_laui)).model_dump()
        cur = next((s for s in card.get("steps") or [] if s.get("id") == step_id), {})
        if cur.get("status") == "running" and cur.get("thread_laui"):
            t = await self.thread_service.get_thread(cur["thread_laui"])
            thread_terminal = not t or t.state in _TERMINAL_STATES
        try:
            run = await self.wiki_service.approve_step(
                wiki_laui,
                step_id,
                get_user_laui(),
                thread_terminal=thread_terminal,
                all_remaining=body.all,
            )
        except ValueError as e:
            # Logged so the error's debug link (AM tab) shows why approval was refused.
            log_error(
                "am",
                "AgentManager",
                "wiki_step_approve",
                f"wiki={wiki_laui} step={step_id} refused: {e}",
            )
            raise HTTPException(status_code=409, detail=str(e))
        try:
            res = await self.run_agent_task(
                RunAgentTaskRequest(
                    agent_task_laui=ObjectId(run["agent_laui"]),
                    prompt=run["prompt"],
                    thread_laui=ObjectId(body.thread_laui),
                    source_wiki_laui=wiki_laui,
                )
            )
        except HTTPException as e:
            await self.wiki_service.fail_step(
                str(wiki_laui), run["step_ids"], f"run could not start: {e.detail}"
            )
            raise
        steps = await self.wiki_service.set_step_thread(
            str(wiki_laui), run["step_ids"], str(res.thread_laui)
        )
        return {"steps": steps, "thread_laui": str(res.thread_laui)}


from fastapi import Request


def get_agent_manager(request: Request) -> AgentManager:
    return request.app.state.agent_manager
