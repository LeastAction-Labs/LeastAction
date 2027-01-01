# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The shared four-phase agent operator shell (provider-agnostic).

This is the one chat-loop shell from ``agent_design.md`` §3.2 — `initialize /
run / check_completion / finish`, the exact contract `OperatorExecutor.validate()`
enforces, so it runs under core's existing `OperatorExecutor`. It is **not**
re-implemented per provider.

The only per-provider, per-agent piece is the generated ``run_model`` carried on
the ``agent_task`` item's own ``codeblock``. ``run_model`` is a **streaming
generator** yielding text chunks:

    run_model(connection, messages, output_schema) -> Iterator[str]   # or one final value

The shell owns the **stream + cancel loop** (the part a naive stop button gets
wrong): it checks a thread-scoped ``cancel_event`` between chunks
and, on cancel, closes the generator — which closes the provider's HTTP stream
and actually halts generation (the AbortController equivalent) — then returns the
partial so the caller can persist it. Connection arrives on the task object
(resolved from ``connection_laui`` upstream), never inline on the item.
"""

from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.core.celery.utils import create_module_from_codeblock, load_module


def _build_messages(task: dict) -> list:
    """Provider-neutral message list from system prompt + history + new prompt."""
    msgs: list = []
    system_prompt = task.get("system_prompt") or ""
    if system_prompt:
        msgs.append(SystemMessage(content=system_prompt))
    for m in task.get("history") or []:
        content = m.get("content", "")
        if m.get("role") == "assistant":
            msgs.append(AIMessage(content=content))
        else:
            msgs.append(HumanMessage(content=content))
    prompt = task.get("prompt") or ""
    if prompt:
        msgs.append(HumanMessage(content=prompt))
    return msgs


def _chunk_text(chunk: Any) -> str:
    if isinstance(chunk, str):
        return chunk
    content = getattr(chunk, "content", None)
    return content if isinstance(content, str) else ("" if content is None else str(content))


def _final_text(result: Any) -> str:
    """Normalise a non-streaming run_model return (e.g. structured output)."""
    raw = result.get("raw") if isinstance(result, dict) else result
    if raw is None and isinstance(result, dict):
        for key in ("text", "content", "reply", "parsed"):
            if result.get(key) is not None:
                raw = result[key]
                break
    text = getattr(raw, "content", None)
    return text if isinstance(text, str) else (raw if isinstance(raw, str) else str(raw))


def _usage_of(message: Any) -> dict:
    """Best-effort token usage off a LangChain message/chunk, for the AM chat
    loop's cost estimate. Returned whole — ``input_token_details`` carries the
    cache-read/write split, which is most of the bill once caching is on, and
    pricing cannot recover it if this trims the dict down. Empty if unavailable."""
    usage = getattr(message, "usage_metadata", None)
    return dict(usage) if isinstance(usage, dict) and usage else {}


def initialize(task: dict) -> dict:
    # Nothing external to set up; the provider client is built inside run_model,
    # whose SDK is a dependency of the generated codeblock, not of this shell.
    return {"ready": True}


def run(task: dict, client: Any) -> dict:
    codeblock = task.get("codeblock") or {}
    if not codeblock:
        return {"status": "failed", "error": "agent_task has no run_model codeblock to run."}

    connection = task.get("connection") or {}
    cancel_event = task.get("cancel_event")
    messages = _build_messages(task)
    work_dir = Path(task.get("operators_dir") or "/tmp/la/am")
    files = create_module_from_codeblock(
        codeblock, work_dir, str(task.get("last_run_session_id") or "")
    )

    chunks: list[str] = []
    cancelled = False
    usage: dict = {}
    try:
        module = load_module(files[0])
        if not hasattr(module, "run_model") or not callable(module.run_model):
            return {
                "status": "failed",
                "error": "codeblock missing run_model(connection, messages, output_schema).",
            }
        result = module.run_model(connection, messages, task.get("output_schema"))

        if hasattr(result, "__next__"):  # streaming generator/iterator of chunks
            agg: Any = None  # accumulate message chunks so the final usage_metadata is complete
            try:
                for chunk in result:
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
                    chunks.append(_chunk_text(chunk))
                    if not isinstance(chunk, str):
                        try:
                            agg = chunk if agg is None else agg + chunk
                        except Exception:
                            pass
            finally:
                # Closing the generator closes langchain's underlying HTTP stream
                # -> the provider stops generating (propagate the abort, not just
                # stop reading at our end).
                close = getattr(result, "close", None)
                if close:
                    try:
                        close()
                    except Exception:
                        pass
            text = "".join(chunks)
            usage = _usage_of(agg)
        else:  # non-streaming run_model (structured output): one final value
            text = _final_text(result)
            usage = _usage_of(result.get("raw") if isinstance(result, dict) else result)
    finally:
        for f in files:
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass

    return {
        "status": "cancelled" if cancelled else "success",
        "output": {"reply": text, "usage": usage},
    }


def check_completion(task: dict, client: Any, result: Any) -> dict:
    # Phase 0.5 single-turn: a completed run() is terminal.
    if isinstance(result, dict):
        return {"status": result.get("status", "success"), "output": result.get("output", {})}
    return {"status": "success"}


def finish(task: dict, client: Any, completion: Any, result: Any) -> None:
    return None
