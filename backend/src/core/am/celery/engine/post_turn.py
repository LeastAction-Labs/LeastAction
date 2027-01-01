# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""End-of-turn net shared by the legacy and deep engines: one cheap model call
per turn -> durable user facts (memory) + an optional skill update, routed to
the right skill via the mode-gated ``refine_skill`` policy. Thin wrapper
around ``AgentChatLoop``'s battle-tested extraction/parsing so the two engines
don't diverge on prompt wording or JSON parsing.
"""

import asyncio
import re
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic_mongo import PydanticObjectId

from src.core.am.celery.proxy.memory import MemoryProxy
from src.core.am.celery.schema import AgentRunContext
from src.core.am.config import AMConfig
from src.core.am.celery.operators.chat_loop import (
    _CHECKPOINT_FACTS_ONLY,
    AgentChatLoop,
    _checkpoint_sys,
)
from src.common.logger.logger import log_error, log_info
from src.core.am.skill_refinement.api_request import RefineSkillRequest
from src.core.am.wiki.api_request import WikiIngestDocumentsRequest
from src.core.celery.client import APIClient


_CONVERSATION_KIND = "conversation"


async def remember_conversation(
    ctx: AgentRunContext,
    item: Any,
    user_text: str,
    assistant_text: str,
    api_client: APIClient,
    team_laui: PydanticObjectId,
) -> None:
    if not getattr(item, "auto_memory_enabled", True):
        return
    user_text = (user_text or "").strip()
    assistant_text = (assistant_text or "").strip()
    if not user_text and not assistant_text:
        return
    # agent_task items have no team_laui field; an agent lives in its team's folder
    team_laui = team_laui or getattr(item, "parent_laui", None)
    if not team_laui:
        return

    turn = ctx.thread_laui
    body = "\n\n".join(
        part
        for part in (
            f"User: {user_text}" if user_text else "",
            f"Assistant: {assistant_text}" if assistant_text else "",
        )
        if part
    )
    try:
        res = await api_client.ingest_documents(
            WikiIngestDocumentsRequest(
                name=f"Conversation {turn}",
                documents=[{"key": f"turn-{ctx.session_id}", "text": body}],
                collection_name=f"thread_{turn}",
                team_laui=team_laui,
                source="thread",
                source_id=str(turn),
                tags=["conversation"],
            ),
            ctx.user_access_token,
        )
        if res.get("error"):
            log_error(
                "am", "engine.post_turn", "remember_conversation", f"thread={turn}: {res['error']}"
            )
    except Exception as e:
        log_error("am", "engine.post_turn", "remember_conversation", f"thread={turn}: {e}")


async def maybe_checkpoint(
    cfg: AMConfig,
    memory: MemoryProxy,
    api: APIClient,
    ctx: AgentRunContext,
    item: Any,
    connection: dict,
    run_model: Any,
    skills: list[dict],
    user_text: str,
    refined: set[str] | None = None,
) -> None:
    """Deep-engine counterpart to ``AgentChatLoop._maybe_checkpoint``: same
    policy, driven by an already-resolved ``run_model`` callable (the deep
    engine doesn't materialise a codeblock, so it passes a small closure over
    its own ``ChatAnthropic`` instance instead)."""
    if not getattr(item, "auto_memory_enabled", True):
        return
    ut = (user_text or "").strip()
    if len(ut.split()) < 8 or re.match(r"^(yes|no|ok|run it|cancel|stop|sure)\.?$", ut, re.I):
        return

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
            HumanMessage(content=f"Latest user message:\n{user_text}\n\nJSON:"),
        ]
        text = await asyncio.to_thread(AgentChatLoop._call_extract, run_model, connection, msgs)
        data = AgentChatLoop._parse_json(text)

        facts = [str(f).strip() for f in (data.get("facts") or []) if str(f).strip()][:5]
        for f in facts:
            await memory.write(
                ctx.user_access_token,
                str(ctx.agent_task_laui),
                f,
                getattr(item, "parent_laui", None),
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
            target = None
            sidx = data.get("skill")
            if isinstance(sidx, int | float) and not isinstance(sidx, bool):
                n = int(sidx)
                if 1 <= n <= len(editable):
                    target = editable[n - 1]
            if target is None:
                target = editable[0]
            res = await api.refine_skill(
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
                "engine.post_turn",
                "refinement",
                f"thread={ctx.thread_laui} net skill={target['laui']} -> {res.get('status')}",
            )
        if facts:
            log_info(
                "am",
                "engine.post_turn",
                "memory",
                f"thread={ctx.thread_laui} wrote {len(facts)} memories",
            )
    except Exception as e:
        log_error("am", "engine.post_turn", "maybe_checkpoint", f"{e}")
