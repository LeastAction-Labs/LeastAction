# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import os
connection_type = "bedrock"

connection = {
    "provider": "bedrock",
    "model": os.getenv("BEDROCK_QWEN_MODEL", "qwen.qwen3-32b-v1:0"),
    "region": os.getenv("BEDROCK_REGION", "us-east-1"),
    "aws_access_key_id": "",
    "aws_secret_access_key": "",
    "aws_session_token": "",
    "service_tier": os.getenv("BEDROCK_SERVICE_TIER", "flex"),
    "token_limit": 8192
}

prompt = "Configure a Qwen model hosted on AWS Bedrock. Set model to the Bedrock model id (e.g. qwen.qwen3-32b-v1:0) or, if your account serves Qwen only through a cross-region inference profile, that profile's id (e.g. us.qwen.qwen3-32b-v1:0) — run `aws bedrock list-inference-profiles` to see which applies. Set region to the region where that model is enabled. Leave the AWS keys empty to use the instance IAM role."

install_docs = """# QwenBedrockApi — Connection Setup

Runs a **Bedrock-hosted** Qwen model through the Bedrock Converse API
(`ChatBedrockConverse`). Use this instead of QwenApi when AWS hosts the model
rather than your own vLLM/Ollama server.

The model must be **enabled in your AWS account** for the chosen region
(Bedrock console -> Model access) before it can be invoked, and the calling
identity needs `bedrock:InvokeModel` / `bedrock:Converse` on it.

## Bare model id or inference profile id?

Which form works is **account- and region-specific**, so check rather than
assume — using the wrong one fails with `ValidationException: The provided
model identifier is invalid.`

```
aws bedrock list-inference-profiles --region us-east-1 \
  --query "inferenceProfileSummaries[?contains(inferenceProfileId,'qwen')]"
aws bedrock list-foundation-models --region us-east-1 \
  --query "modelSummaries[?contains(modelId,'qwen')].modelId"
```

* If a **Qwen inference profile is listed**, use its id — it carries a geography
  prefix (`us.` for us-east-1 / us-west-2, `eu.` for Europe, `apac.` for
  Asia-Pacific). A cross-region profile may serve the request from any region in
  its geography, which matters if you have data residency requirements.
* If **no Qwen profile is listed** but the foundation model is, use the **bare
  id** (`qwen.qwen3-32b-v1:0`). This is the common case: Qwen is offered
  on-demand in these regions and the prefixed id is rejected.

Leave the AWS keys empty to use the instance/task IAM role — the recommended
setup on EC2/ECS. Fill them in only for local development or cross-account
access. Empty strings are treated as "not set", so the boto3 credential chain
resolves the role normally.

## Fields

| Field                 | Required | Description                                                     |
|-----------------------|----------|-----------------------------------------------------------------|
| provider              | Yes      | Must be "bedrock" — routes through ChatBedrockConverse           |
| model                 | Yes      | Bedrock model id (qwen.qwen3-32b-v1:0) or inference profile id   |
| region                | Yes*     | AWS region where the model is enabled (e.g. us-east-1)           |
| aws_access_key_id     | No       | Leave empty to use the IAM role                                  |
| aws_secret_access_key | No       | Leave empty to use the IAM role                                  |
| aws_session_token     | No       | Only for temporary STS credentials                               |
| service_tier          | No       | flex (default) / default / priority / reserved                   |
| token_limit           | No       | Max tokens per request (default 8192)                            |

## Processing tier

`service_tier` defaults to **flex**: noticeably cheaper per token, at the cost
of higher and less predictable latency. That is the right trade for agent work,
which is bulk and asynchronous rather than interactive.

Set it to `default` if you want standard latency (an interactive, user-facing
agent), or `priority` for the lowest latency at a premium. Flex is not offered
for every model/region combination; if Bedrock rejects it, switch to `default`.
Leave the field empty to use whatever your account defaults to.

\\* Falls back to `am.bedrock_region` in system.yml, then BEDROCK_REGION /
AWS_REGION / AWS_DEFAULT_REGION.
"""

guide_docs = """# QwenBedrockApi — Connection Guide

Used by agent_task / subagent items that should run on Qwen via AWS Bedrock.
Any agent_task or subagent whose `connection_laui` points at this item builds
its chat model with ChatBedrockConverse against your AWS account.

Bedrock is billed by AWS, not per-token through this platform, but the agent's
reported cost is still an estimate from AWS list prices (Qwen 3 32B: $0.15 per
1M input tokens, $0.60 per 1M output). Treat it as a guide for the thread's
cost ceiling, not a bill — AWS Cost Explorer is the source of truth.

Qwen 3 is a reasoning model: its thinking trace appears in the transcript as a
collapsed "thinking" line above each step, separate from its answer.

Because Bedrock fronts many model families behind one API, the same connection
shape works for any Bedrock model: change `model` to a Gemma, Llama or other
Bedrock id and nothing else needs to change. Note that cost is only priced for
families listed in `src/am/engine/pricing.py`; others report $0.
"""

description = "Qwen on AWS Bedrock (Converse API) for agent_task/subagent model selection."

publisher = "LeastAction"

metadata = {
    "service": "AWS Bedrock",
    "category": "AI",
    "tags": ["qwen", "bedrock", "aws", "ai", "llm", "connection"]
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"]
}
