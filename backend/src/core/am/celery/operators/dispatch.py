# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Routes one agent_task turn to the legacy chat loop or the deep engine.

An agent_task opts into the deep engine by setting ``engine: "deep"`` or by
having a non-empty ``subagents`` config (delegation only exists on that
engine). Everything else keeps running on ``AgentChatLoop`` unchanged.
"""

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from src.core.am.celery.proxy.thread import ThreadProxy
from src.core.am.config import AMConfig
from src.core.am.celery.engine.deep_engine import DeepAgentEngine
from src.core.am.celery.operators.chat_loop import AgentChatLoop
from src.core.am.celery.schema import AgentRunContext
from src.core.api.utils import convert_objectid_to_str
from src.core.celery.client import APIClient


def uses_deep_engine(item: Any) -> bool:
    return bool(getattr(item, "engine", None) == "deep" or getattr(item, "subagents", None))


async def run_agent_turn(
    ctx: AgentRunContext,
    api_client: APIClient,
    thread_manager: ThreadProxy,
    am_config: AMConfig,
    legacy_chat_loop: AgentChatLoop,
    lg_checkpointer: BaseCheckpointSaver,
) -> dict:
    """Loads the agent_task item once and routes to the matching engine."""
    item = await api_client.get_item(
        ctx.user_access_token, str(ctx.agent_task_laui), ctx.session_id
    )
    if uses_deep_engine(item):
        engine = DeepAgentEngine(
            api_client=api_client,
            thread_manager=thread_manager,
            am_config=am_config,
            checkpointer=lg_checkpointer,
        )
        return convert_objectid_to_str(await engine.run(ctx))
    return convert_objectid_to_str(await legacy_chat_loop.run(ctx))
