# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM Celery task definitions (queue ``la_agents``).

Sync -> async bridge identical in shape to ``src.core.celery.registry.tasks``:
the worker holds one event loop and drives the async chat loop on it.
"""

import json
import re
import time
from typing import Any

from bson import ObjectId
from celery.exceptions import SoftTimeLimitExceeded

from src.core.am.celery.app import am_cfg, app
from src.core.am.celery.worker_init import (
    get_am_config,
    get_api_client,
    get_checkpoint_store,
    get_lg_checkpointer,
    get_thread_manager,
    get_worker_loop,
)
from src.core.am.celery.operators.chat_loop import AgentChatLoop
from src.core.am.celery.operators.dispatch import run_agent_turn
from src.core.am.celery.schema import AgentRunContext
from src.common.context_vars.session_context import (
    clear_logger_context,
    clear_session_id,
    set_logger_context,
    set_session_id,
)
from src.common.exceptions import CeleryExecutionError
from src.common.logger.logger import log_error, log_info
from src.core.api.utils import convert_objectid_to_str
from src.core.celery.client import APIClient


@app.task(
    bind=True,
    name="am.execute_agent_task",
    soft_time_limit=am_cfg.soft_time_limit,
    time_limit=am_cfg.hard_time_limit,
    queue=am_cfg.agent_queue,
)
def execute_agent_task(self, ctx_dict: dict[str, Any]):
    """Run (or resume) one turn of an agent_task thread."""
    session_id = ctx_dict.get("session_id", "")
    thread_laui = ctx_dict.get("thread_laui", "")
    if not session_id or not thread_laui:
        raise CeleryExecutionError("Missing session_id/thread_laui in agent run context")

    set_session_id(session_id)
    set_logger_context(
        {
            "thread_laui": thread_laui,
            "agent_task_laui": ctx_dict.get("agent_task_laui", ""),
        }
    )
    loop = get_worker_loop()
    ctx = AgentRunContext(**ctx_dict)
    try:
        chat_loop = AgentChatLoop(
            api_client=get_api_client(),
            thread_manager=get_thread_manager(),
            checkpoint_store=get_checkpoint_store(),
            am_config=get_am_config(),
        )
        log_info("am", "execute_agent_task", "started", f"thread={thread_laui}")
        return loop.run_until_complete(
            run_agent_turn(
                ctx,
                api_client=get_api_client(),
                thread_manager=get_thread_manager(),
                am_config=get_am_config(),
                legacy_chat_loop=chat_loop,
                lg_checkpointer=get_lg_checkpointer(),
            )
        )
    except SoftTimeLimitExceeded:
        # Celery's per-task time budget ran out mid-run (signal-based — fires on
        # Linux workers; on Windows dev the heartbeat/staleness reconciliation in
        # GET /thread covers the same failure). Leave a truthful terminal state
        # instead of a thread stuck in `running`.
        log_error("am", "execute_agent_task", "soft_time_limit", f"thread={thread_laui}")
        note = "Worker time limit reached - run abandoned; partial work saved."
        _mark_thread_error(ctx, loop, thread_laui, note, error=note)
        raise
    except Exception as e:
        log_error("am", "execute_agent_task", "failed", f"thread={thread_laui}: {e}")
        # Engines set their own terminal state on handled failures; this is the
        # backstop for anything that escaped (so a crash never strands `running`).
        # Record why, so the thread does not just say "error": a keyless model
        # connection, a bad model id and a network blip all looked the same.
        _mark_thread_error(ctx, loop, thread_laui, None, error=f"{type(e).__name__}: {e}"[:500])
        raise
    finally:
        clear_session_id()
        clear_logger_context()


def _mark_thread_error(
    ctx: AgentRunContext, loop, thread_laui: str, note: str | None, error: str | None = None
) -> None:
    """Best-effort: flip a still-live thread to ERROR, recording ``error`` as the
    reason (+ optional transcript note). Never raises — this runs on failure paths
    that will re-raise."""
    from src.core.am.thread.schema import ThreadState
    from src.core.am.transcript.schema import Role

    async def _mark() -> None:
        tm = get_thread_manager()
        thread = await tm.get_thread(ObjectId(thread_laui), ctx.user_access_token)
        state = thread.state
        if state not in (ThreadState.RUNNING, ThreadState.SCHEDULED):
            return  # engine already left a truthful terminal state
        if note:
            import time as _time

            await tm.append_turn(
                thread_laui=ObjectId(thread_laui),
                role=Role.SYSTEM,
                content=note,
                auth_token=ctx.user_access_token
            )
        await tm.set_state(ObjectId(thread_laui), ThreadState.ERROR, ctx.user_access_token, error=error)

    try:
        loop.run_until_complete(_mark())
    except Exception as e:  # noqa: BLE001
        log_error("am", "execute_agent_task", "mark_error_failed", f"thread={thread_laui}: {e}")


@app.task(
    bind=True,
    name="am.execute_agent_action",
    soft_time_limit=am_cfg.soft_time_limit,
    time_limit=am_cfg.hard_time_limit,
    queue=am_cfg.agent_queue,
)
def execute_agent_action(self, ctx_dict: dict[str, Any]):
    """Deterministically replay one approved external action: run the exact
    tool call captured on a pending_approval agent_action, then record the
    outcome (done/failed) on the same item. No LLM — the previewed call runs."""
    item_laui = ctx_dict.get("item_laui", "")
    token = ctx_dict.get("user_access_token", "")
    session_id = ctx_dict.get("session_id", "")
    if not item_laui or not token:
        raise CeleryExecutionError("Missing item_laui/user_access_token in agent action context")

    set_session_id(session_id)
    set_logger_context({"agent_action_laui": item_laui})
    loop = get_worker_loop()
    try:
        log_info("am", "execute_agent_action", "started", f"action={item_laui}")
        return loop.run_until_complete(_run_agent_action(item_laui, token, api_client=get_api_client()))
    except Exception as e:
        log_error("am", "execute_agent_action", "failed", f"action={item_laui}: {e}")
        raise
    finally:
        clear_session_id()
        clear_logger_context()


def _transform_payload(payload: dict, result: str, failed: bool) -> dict:
    _URL_RE = re.compile(r"https?://[^\s\"'<>)\]}]+")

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

    def _summarize(tool_name: str, verb: str, data: dict, failed: bool) -> tuple[str, str | None]:
        """Deterministic 'what happened' summary + external URL from the parsed tool result."""
        if failed:
            return f"{verb} — failed", None
        return verb, data.get("url") or data.get("html_url")

    data = _parse(result)
    status = data.get("status")
    result_failed = failed or status in ("failed", "error") or data.get("result") is False
    no_changes = not result_failed and status == "no_changes"
    payload["status"] = "failed" if result_failed else ("skipped" if no_changes else "done")
    payload["result_summary"] = (result or "") or None
    summary, url = _summarize(payload.get("tool_name", ""), payload.get("summary", ""), data, result_failed)
    payload["summary"] = summary
    url = url or _extract_url(result or "")
    payload["external_url"] = url if url else None
    payload["finished_at"] = time.time()
    return payload


async def _run_agent_action(item_laui: str, token: str, api_client: APIClient) -> dict:
    import json

    from src.core.am.mcp.action.store import AgentActionStore
    from src.core.am.mcp.client import AMMCPClient

    cfg = get_am_config()
    item = convert_objectid_to_str((await api_client.get_item(token, item_laui)).model_dump())
    if not item:
        log_error("am", "execute_agent_action", "no_item", f"action={item_laui}")
        return {"ok": False, "error": "item not found"}
    # Only the columns /catalog/create accepts. The full record also carries server
    # metadata (created_at is a datetime) that cannot be posted back, so recording the
    # outcome raised and an approved action stayed on "executing" after it had run.
    item = AgentActionStore(api_client).writable(item)
    tool_name = item.get("tool_name")
    if not tool_name:
        item["status"] = "failed"
        await api_client.create_item(token, item)
        return {"ok": False, "error": "no tool_name captured"}
    try:
        args = json.loads(item.get("call_args") or "{}")
    except Exception:
        args = {}
    try:
        async with AMMCPClient(token, cfg, api_client, thread_laui=item.get("thread_laui"), replay=True) as mcp:
            result = await mcp.call(tool_name, args)
    except Exception as e:  # e.g. the MCP session could not be opened
        log_error("am", "execute_agent_action", "replay_failed", f"action={item_laui}: {e}")
        result = f"Tool '{tool_name}' failed: {e}"
    failed = result.startswith(f"Tool '{tool_name}' failed:")
    payload = _transform_payload(item, result, failed=failed)
    await api_client.create_item(token, payload)

    return {"ok": not failed}


@app.task(name="am.transcript_archive", queue=am_cfg.agent_queue)
def transcript_archive():
    """Hot -> warm -> cold transcript tiering (App D.3). Placeholder entrypoint;
    the tiering job lands with the retention work."""
    log_info("am", "transcript_archive", "noop", "transcript archive not yet enabled")
    return {"archived": 0}
