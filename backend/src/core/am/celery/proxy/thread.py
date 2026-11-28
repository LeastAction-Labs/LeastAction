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
from datetime import UTC, datetime
import time
from typing import Any
from bson.objectid import ObjectId
import redis.asyncio as aioredis
from pydantic_mongo import PydanticObjectId

from src.core.am.api_request import UpdateThreadRequest
from src.core.am.config import (
    CANCEL_CHANNEL_PREFIX,
    PUSH_STREAM_PREFIX,
    AMConfig,
)
from src.common.logger.logger import log_info
from src.common.secrets import get_secret
from src.core.am.thread.api_request import TurnRequest
from src.core.am.thread.schema import Thread, ThreadState
from src.core.am.transcript.schema import Role

import time
from typing import Any

from src.core.celery.client import APIClient


class ThreadProxy:
    def __init__(self, am_config: AMConfig, api_client: APIClient) -> None:
        self.redis: Any = aioredis.from_url(get_secret("REDIS_URL"), decode_responses=True)
        self.am_config = am_config
        self.api_client = api_client

    async def close(self) -> None:
        if self.redis is not None:
            await self.redis.aclose()
            self.redis = None

    async def get_thread(self, thread_laui: PydanticObjectId, auth_token: str) -> Thread:
        return await self.api_client.get_thread(thread_laui, auth_token)

    async def set_state(self, thread_laui: PydanticObjectId, state: ThreadState, auth_token: str,
                        error: str | None = None, ) -> None:
        """Move the thread to ``state``, recording ``error`` when one caused it.

        A thread that fails used to store the state and nothing else, so the UI
        could say "error" and never why — a run killed by a bad Bedrock model id
        looked exactly like one killed by a network blip, and answering "why did
        this fail?" meant an engineer grepping the log store by session id.

        The reason is cleared on every non-error transition so a thread that
        errors, is fixed and re-run does not keep showing the stale reason.
        """
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            state=state,
        )
        if error:
            body.error = error

        return await self.api_client.update_thread(body, auth_token)

    async def raise_limits(self, thread_laui: PydanticObjectId, auth_token: str, extra_turns: int = 0, extra_tool_calls: int = 0) -> None:
        """User chose to keep going past a run limit: grant this thread extra
        turns / tool calls on top of its agent_task's configured budget."""
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            limit_extra_runs=extra_turns,
            limit_extra_tool_calls=extra_tool_calls
        )
        return await self.api_client.update_thread(body, auth_token)

    async def waive_cost_ceiling(self, thread_laui: PydanticObjectId, auth_token: str) -> None:
        """User chose to continue past the cost ceiling — every later run of
        this thread ignores the item's cost_ceiling_thread_usd."""
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            cost_ceiling_waived=True
        )
        return await self.api_client.update_thread(body, auth_token)

    async def add_source_wikis(self, thread_laui: PydanticObjectId, source_wiki_lauis: list[PydanticObjectId], auth_token: str) -> list[PydanticObjectId]:
        if not source_wiki_lauis:
            thread = await self.api_client.get_thread(thread_laui, auth_token)
            return thread.source_wiki_lauis
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            source_wiki_lauis=source_wiki_lauis,
            return_thread=True
        )
        thread = Thread(**await self.api_client.update_thread(body, auth_token))
        return thread.source_wiki_lauis

    async def set_skill_lauis(self, thread_laui: PydanticObjectId, skill_lauis: list[PydanticObjectId], auth_token: str) -> None:
        """Record the skills this run actually loaded into its system prompt.

        The agent's configured skills are a *default*; what a given turn ran on is
        a property of the thread (a subagent override, or a skill added/removed
        between conversations). The right rail reads this so it shows what THIS
        chat is running on rather than the agent's current config."""
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            skill_lauis=skill_lauis
        )
        return await self.api_client.update_thread(body, auth_token)

    async def heartbeat(self, thread_laui: PydanticObjectId, auth_token: str) -> None:
        """Liveness proof from the worker driving this thread's current run."""
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            last_heartbeat=datetime.now(UTC)
        )
        return await self.api_client.update_thread(body, auth_token)

    async def add_cost(self, thread_laui: PydanticObjectId, cost_usd: float, auth_token: str) -> float:
        """Increment cumulative cost; returns the new total (for ceiling checks)."""
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            total_cost_usd=cost_usd,
            return_thread=True
        )
        thread = Thread(**await self.api_client.update_thread(body, auth_token))
        return thread.total_cost_usd

    # ---- transcript ----
    async def append_turn(
        self, role: Role, content: str,
        thread_laui: PydanticObjectId,
        auth_token: str,
        meta: dict[str, Any] | None = None,
        cost_usd: float | None = None,
    ) -> int:
        return await self.api_client.append_turn(
            body=TurnRequest(
                role=role,
                content=content,
                meta=meta,
                thread_laui=thread_laui,
                cost_usd=cost_usd
            ),
            auth_token=auth_token
        )

    async def set_title(self, thread_laui: PydanticObjectId, calling_user_laui: str, title: str, auth_token: str) -> None:
        """User-chosen matter name (frontend §3.3.2 inline rename), owner-scoped."""
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            title=title,
            calling_user_laui=ObjectId(calling_user_laui)
        )
        return await self.api_client.update_thread(body, auth_token)

    # ---- HITL approvals (deep engine interrupts) ----
    async def set_pending_approvals(self, thread_laui: PydanticObjectId, actions: list[dict], auth_token: str) -> None:
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            pending_approvals=actions
        )
        return await self.api_client.update_thread(body, auth_token)

    async def clear_pending_approvals(self, thread_laui: PydanticObjectId, auth_token: str) -> None:
        body = UpdateThreadRequest(
            thread_laui=thread_laui,
            pending_approvals=[]
        )
        return await self.api_client.update_thread(body, auth_token)

    # ---- push transport (Redis) ----
    async def publish_push(self, thread_laui: PydanticObjectId, prompt: str) -> None:
        await self.redis.xadd(f"{PUSH_STREAM_PREFIX}{str(thread_laui)}", {"prompt": prompt, "ts": str(time.time())})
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

    # ---- cancellation ----
    async def request_cancel(self, thread_laui: PydanticObjectId, auth_token: str) -> None:
        await self.api_client.update_thread(
            UpdateThreadRequest(
                thread_laui=thread_laui,
                cancel_requested=True
            ),
            auth_token
        )
        r = self.redis()
        await r.publish(f"{CANCEL_CHANNEL_PREFIX}{thread_laui}", "cancel")

    async def is_cancelled(self, thread_laui: PydanticObjectId, auth_token: str) -> bool:
        thread = await self.get_thread(thread_laui, auth_token)
        return thread.cancel_requested

    async def wait_cancelled(self, thread_laui: PydanticObjectId, auth_token: str, poll_interval: float = 0.5) -> None:
        """Return as soon as this thread is cancelled — via the Redis cancel
        channel (instant) or a Mongo ``cancel_requested`` poll (fallback). The
        caller runs this as a task and cancels it when the turn finishes; the
        streaming shell checks the resulting ``cancel_event`` between chunks."""
        channel = f"{CANCEL_CHANNEL_PREFIX}{thread_laui}"
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(channel)
        try:
            if await self.is_cancelled(thread_laui, auth_token):  # raced ahead of subscribe
                return
            while True:
                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=poll_interval
                )
                if msg is not None:
                    return  # cancel published on the channel (instant)
                if await self.is_cancelled(thread_laui, auth_token):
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
