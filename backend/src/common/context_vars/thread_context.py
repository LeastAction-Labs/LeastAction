# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The agent thread a request is being made on behalf of.

Carried end-to-end as the ``X-LA-Thread`` header: the agent engine puts it on its
MCP client, ``auth_middleware`` reads it into this context var, and ``mcp_api``
puts it back on the outgoing call — so an AM endpoint reached via
agent -> /mcp -> tool -> /api/v1/am knows the conversation without the model
having to remember to pass it as a tool argument. Purely a provenance tag; it
grants nothing, so a forged value can only mis-file an artifact the caller was
already entitled to create.
"""

from contextlib import contextmanager
from contextvars import ContextVar

thread_laui_context_var: ContextVar[str] = ContextVar("thread_laui", default="")

# Header used on both hops. Kept here so client and middleware can't drift apart.
THREAD_HEADER = "X-LA-Thread"


def get_thread_laui() -> str:
    """The current agent thread, or "" outside an agent run (UI, cron, plain API)."""
    return thread_laui_context_var.get() or ""


def set_thread_laui(thread_laui: str | None):
    """Returns the reset token."""
    return thread_laui_context_var.set(thread_laui or "")


@contextmanager
def thread_context(thread_laui: str | None):
    token = thread_laui_context_var.set(thread_laui or "")
    try:
        yield
    finally:
        thread_laui_context_var.reset(token)


def stamp_thread_provenance(payload: dict) -> dict:
    """Tag a catalog create payload with the conversation making it, in place.

    Only ``doc_wiki`` carries ``created_by_thread_laui`` (it is the only schema
    that declares it), and only an agent run has a thread — so outside one this
    is a no-op and a document a user creates by hand stays unattributed, which
    is correct: it belongs to no chat.

    Call this from the AGENT's creation paths only. Deliberately not applied at
    the catalog orchestrator: that is core, it serves manual user creates too,
    and it has no business knowing what an agent thread is.
    """
    if (
        str(payload.get("item_type") or "").split(".")[0] == "doc_wiki"
        and not payload.get("created_by_thread_laui")
        and (thread_laui := get_thread_laui())
    ):
        payload["created_by_thread_laui"] = thread_laui
    return payload
