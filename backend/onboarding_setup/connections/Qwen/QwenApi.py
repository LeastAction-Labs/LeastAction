# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import os
connection_type = "qwen"

connection = {
    "provider": "qwen",
    "base_url": os.getenv("QWEN_BASE_URL", ""),
    "api_key": os.getenv("QWEN_API_KEY", ""),
    "model": "qwen2.5-72b-instruct",
    "token_limit": 8192
}

prompt = "Configure a self-hosted Qwen connection. Set base_url to your OpenAI-compatible Qwen server (vLLM/TGI/SGLang/Ollama), e.g. http://qwen-vllm:8000/v1. api_key is usually not needed for a self-hosted server. To use Qwen on AWS Bedrock instead, use the QwenBedrockApi connection."

install_docs = """# QwenApi — Connection Setup

Points at a **self-hosted** Qwen model served behind an OpenAI-compatible API
(vLLM, TGI, SGLang, or Ollama). Set base_url to that server's `/v1` endpoint,
either directly or via the QWEN_BASE_URL env var. If the server doesn't
require auth, leave api_key empty.

If base_url is left empty here, the install-wide default from
`am.qwen_base_url` in system.yml (or QWEN_BASE_URL) is used instead.

For Qwen hosted on **AWS Bedrock**, use the QwenBedrockApi connection instead —
Bedrock speaks its own Converse API, not the OpenAI protocol.

## Fields

| Field       | Required | Description                                                      |
|-------------|----------|------------------------------------------------------------------|
| provider    | Yes      | Must be "qwen" — routes this connection through ChatOpenAI        |
| base_url    | No*      | OpenAI-compatible endpoint (e.g. http://qwen-vllm:8000/v1)        |
| api_key     | No       | Only if your server requires it (or set QWEN_API_KEY)             |
| model       | Yes      | Model id as served (e.g. qwen2.5-72b-instruct)                    |
| token_limit | No       | Max tokens per request (default 8192)                             |

\\* Falls back to `am.qwen_base_url` / QWEN_BASE_URL if omitted.
"""

guide_docs = """# QwenApi — Connection Guide

Used by agent_task / subagent items that want to run on a self-hosted Qwen
model instead of Anthropic. Any agent_task or subagent whose `connection_laui`
points at this item builds its chat model via ChatOpenAI against your Qwen
server — no per-token API bill, so cost is tracked as $0.

Attach it to a single subagent (via that subagent's `connection_laui`) to run
one delegated role on Qwen while the lead agent stays on a different model.
"""

description = "Self-hosted Qwen connection (OpenAI-compatible endpoint) for agent_task/subagent model selection."

publisher = "LeastAction"

metadata = {
    "service": "Qwen",
    "category": "AI",
    "tags": ["qwen", "self-hosted", "ai", "llm", "openai-compatible", "connection"]
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"]
}
