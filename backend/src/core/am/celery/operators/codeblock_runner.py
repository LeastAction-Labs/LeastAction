# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Run an agent_task's generated ``codeblock`` to make the model call.

AM does **not** hardcode any provider SDK. The provider integration lives in the
agent_task item's ``codeblock`` — the same generated-codeblock pattern used by
the ``agent`` / AI-chat primitive (``src.core.ai.service``) and by operators
(``src.core.celery.executors``). ``/generate`` produces that codeblock; AM just
loads it (``create_module_from_codeblock`` -> ``load_module``) and invokes the
convention entrypoint:

    module.run(connection, messages, output_schema) -> {"raw": <AIMessage>, ...}

So which provider an agent uses (Anthropic, OpenAI, …) is a property of the
generated code + the ``connection`` item, never of AM. The SDK is a dependency
of the *generated codeblock*, not of this package.
"""

from pathlib import Path
from typing import Any

from src.common.exceptions import AIError
from src.core.celery.utils import create_module_from_codeblock, load_module


def _extract_text(response: Any) -> str:
    """Normalise the codeblock's return into assistant text.

    Accepts the structured ``{"raw": AIMessage, "parsed": ...}`` shape used by
    the generation codeblocks, a bare LangChain message, a plain string, or a
    ``{"text": ...}`` dict — so a chat-style generated codeblock and a
    generation-style one both work.
    """
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        if "raw" in response and response["raw"] is not None:
            return getattr(response["raw"], "content", "") or str(response["raw"])
        for key in ("text", "content", "parsed"):
            if key in response and response[key] is not None:
                val = response[key]
                return val if isinstance(val, str) else str(val)
        return str(response)
    # LangChain AIMessage or similar
    return getattr(response, "content", "") or str(response)


class CodeblockRunner:
    """Loads + invokes an item's generated codeblock. Stateless across calls;
    each ``run`` materialises a fresh module so a long-lived worker picks up new
    code on the next turn."""

    def __init__(self, work_dir: Path) -> None:
        self._dir = Path(work_dir)

    def run(
        self,
        codeblock: dict[str, str],
        connection: dict[str, Any],
        messages: list,
        output_schema: Any = None,
        session_id: str | None = None,
    ) -> str:
        if not codeblock:
            raise AIError(
                "agent_task has no codeblock to run.",
                {"hint": "generate the agent_task code via /generate (item_type=agent_task)"},
            )
        created = create_module_from_codeblock(codeblock, self._dir, session_id)
        module = load_module(created[0])
        try:
            if not hasattr(module, "run") or not callable(module.run):
                raise AIError(
                    "agent_task codeblock is missing the required run() function.",
                    {"expected": "run(connection, messages, output_schema)"},
                )
            response = module.run(connection, messages, output_schema)
            return _extract_text(response)
        finally:
            for f in created:
                try:
                    f.unlink(missing_ok=True)
                except Exception:
                    pass
