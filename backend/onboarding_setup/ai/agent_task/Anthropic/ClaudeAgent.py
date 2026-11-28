# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Seed: a Claude agent_task's generated ``run_model`` codeblock.

This is the *only* per-provider, per-agent piece of an ``agent_task`` (what
``/generate item_type=agent_task`` produces). The four-phase chat-loop shell that
calls it is shared and bundled (``src.core.am.operators.agent_operator_shell``).

``run_model`` is a **streaming generator**: it yields text chunks so the shell can
check the per-thread cancel between chunks and, on cancel, close the generator —
which closes the provider's HTTP stream and actually halts generation. The
connection (provider, model, api_key, token_limit) is resolved from the
agent_task's ``connection_laui`` at run time and passed in — never inline.
"""
bashblock = {
    "install_dependencies.sh": "pip install langchain-anthropic",
}

codeblock = {
    "main.py": '''
from langchain_anthropic import ChatAnthropic


def _stream(llm, messages):
    # Streaming generator: the shell breaks between chunks on cancel; breaking
    # the generator closes the provider stream so generation stops.
    for chunk in llm.stream(messages):
        text = getattr(chunk, "content", "")
        if text:
            yield text


def run_model(connection, messages, output_schema=None, tools=None):
    api_key = connection.get("api_key", "")
    model = connection.get("model", "claude-haiku-4-5-20251001")
    token_limit = connection.get("token_limit", 8192)

    llm = ChatAnthropic(
        anthropic_api_key=api_key,
        model_name=model,
        max_tokens=token_limit,
        temperature=0.0,
        timeout=10000,
        stop=None,
    )

    # MCP-first tool dispatch: non-streaming; the model may emit tool_calls the
    # AM loop executes and feeds back. Returns a dict (not a generator).
    if tools:
        resp = llm.bind_tools(tools).invoke(messages)
        content = resp.content
        if isinstance(content, list):
            content = "".join(
                b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
            )
        return {"content": content or "", "tool_calls": getattr(resp, "tool_calls", []) or [], "raw": resp}

    # Structured output: one final value (dict), not streamed.
    if output_schema:
        return {"raw": llm.with_structured_output(output_schema, include_raw=True).invoke(messages)}

    # Plain chat: return a streaming generator (run_model itself is NOT a generator,
    # so it can also return the dicts above).
    return _stream(llm, messages)
'''
}

connection = {
    "api_key": "YOUR-API-KEY-HERE",
    "model": "claude-haiku-4-5-20251001",
    "token_limit": 10000,
}

prompt = "Claude agent_task — streaming, cancellable single-turn conversation."

description = "Claude agent_task run_model (streaming, cancellable) for the LeastAction Agent Manager."

publisher = "LeastAction"

metadata = {
    "service": "Anthropic",
    "category": "AI Agent",
    "tags": ["anthropic", "claude", "agent_task", "streaming", "am"],
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"],
}
