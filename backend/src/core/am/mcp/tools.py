# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM MCP tools — let an MCP agent drive an agent_task end-to-end for testing.

Registered into core's FastMCP server via a single guarded hook in
``src.core.mcp.server`` (mirroring the guarded ``include_router`` in
``src.core.api.router``). The tools call the AM HTTP endpoints (``/api/v1/am``)
through core's ``mcp_api`` helper — so there is no Python import of ``src.core.am``
from core, and the dependency stays one-directional (AM -> core).
"""

from collections.abc import Callable
from typing import Any

from fastmcp import FastMCP

from src.core.mcp.api_client import mcp_api

AM_MCP_TOOLS = [
    "run_agent_task",
    "push_to_agent_thread",
    "cancel_agent_thread",
    "get_agent_thread",
    "refine_skill",
    "search_wiki",
    "update_wiki",
    "list_skill_refinements",
    "approve_skill_refinement",
    "reject_skill_refinement",
]


def register_am_tools(
    mcp: FastMCP,
    all_tools: list[str],
    check_access: Callable[[str], dict | None],
) -> None:
    """Define the AM tools on ``mcp``, reusing core's tool-access gate and
    advertising the tool names in core's ``all_tools`` list."""
    for name in AM_MCP_TOOLS:
        if name not in all_tools:
            all_tools.append(name)

    @mcp.tool()
    async def run_agent_task(
        agent_task_laui: str,
        prompt: str | None = None,
        thread_laui: str | None = None,
    ) -> dict:
        """Start (or resume) an agent_task conversation and run one turn.

        agent_task_laui: the agent_task catalog item to run.
        prompt: the message that starts/continues the turn (omit to just resume).
        thread_laui: pass an existing thread to continue it; omit to start a new one.

        Returns {thread_laui, session_id, state, celery_task_id}. The run is
        asynchronous — poll get_agent_thread(thread_laui) to watch it progress and
        read the transcript.
        """
        if err := check_access("run_agent_task"):
            return err
        body: dict[str, Any] = {"agent_task_laui": agent_task_laui}
        if prompt is not None:
            body["prompt"] = prompt
        if thread_laui is not None:
            body["thread_laui"] = thread_laui
        return await mcp_api("POST", "am/agent_task/run", json=body)

    @mcp.tool()
    async def push_to_agent_thread(thread_laui: str, prompt: str) -> dict:
        """Send a mid-run message to a live agent_task thread (chat push).

        Delivers the prompt to the running/idle thread; it is picked up at the
        next turn boundary. Use this to talk to an agent while it is working.
        """
        if err := check_access("push_to_agent_thread"):
            return err
        return await mcp_api(
            "POST", "am/thread/push", json={"thread_laui": thread_laui, "prompt": prompt}
        )

    @mcp.tool()
    async def cancel_agent_thread(thread_laui: str) -> dict:
        """Request cancellation of an agent_task thread (and its sub-threads)."""
        if err := check_access("cancel_agent_thread"):
            return err
        return await mcp_api(
            "POST", "am/thread/update", json={"thread_laui": thread_laui, "cancel_requested": True}
        )

    @mcp.tool()
    async def get_agent_thread(thread_laui: str) -> dict:
        """Get an agent_task thread's current state + full transcript.

        Returns {thread_laui, agent_task_laui, state, turns[], total_cost_usd,
        updated_at, error}. ``state`` is one of scheduled / running / suspended /
        idle / awaiting_handover / cost_halted / cancelled / error / success.
        Poll this after run_agent_task to follow the run and read the assistant's
        replies. When ``state`` is "error", ``error`` says why — read it before
        reaching for the log tools.
        """
        if err := check_access("get_agent_thread"):
            return err
        # enhanced=true is what carries the transcript (``turns``); the plain read
        # returns the thread record only.
        return await mcp_api("GET", f"am/thread/{thread_laui}", params={"enhanced": "true"})

    @mcp.tool()
    async def refine_skill(
        skill_laui: str,
        section_to: str,
        section_from: str = "",
        reason: str = "",
    ) -> dict:
        """Record a durable update to one of the calling agent's OWN skills.

        Call this when the user gives a STANDING instruction about how to behave
        ("from now on…", "always…", "never…") OR a durable correction/addition to
        the knowledge in one of your skills (a changed row count, a new column, a
        new pipeline step, a policy). It is NOT for one-off requests.

        skill_laui: your own skill's id — the one named under "[Your own skill]"
            at the end of your instructions. Copy it from there; an id you have
            not read somewhere is an id you invented.
        section_to: the new line/section to add (a concise imperative or fact).
        section_from: the existing text being replaced — omit to append.
        reason: the user's wording that prompted this (for the audit trail).

        Record only what GENERALISES — how to work, what to check, a rule that
        was missing. A fact about the document or deal in front of you belongs
        in that document: written here, every future run inherits it and fills
        the next client's contract with this client's numbers.

        The outcome is decided by the skill's learning_mode (enforced server-side):
        locked -> refused; suggest -> a pending proposal a human must approve;
        auto -> applied now + kept as a record; auto_silent -> applied now, no record.
        Returns {status, mode, applied, skill_laui, refinement_laui}.
        """
        if err := check_access("refine_skill"):
            return err
        return await mcp_api(
            "POST",
            "am/skill/refine",
            json={
                "skill_laui": skill_laui,
                "section_to": section_to,
                "section_from": section_from,
                "reason": reason,
            },
        )

    @mcp.tool()
    async def search_wiki(
        wiki_laui: str,
        query: str,
        top_k: int = 5,
        wiki_lauis: list[str] | None = None,
    ) -> dict:
        """Semantic search over a doc_wiki — retrieve the most relevant chunks from
        a synced knowledge source (a Qdrant collection a VectorSync filled from S3).

        Use this for RAG: when the user asks about content that lives in a wiki/
        knowledge base rather than the live catalog, search it and ground your
        answer in the returned chunks (each has the source `key` to cite).

        wiki_laui: the doc_wiki catalog item to search.
        query: the natural-language question to embed + match.
        top_k: how many chunks to return (default 5).
        Returns {wiki_laui, collection, query, results: [{text, key, score}]}.
        """
        if err := check_access("search_wiki"):
            return err
        payload: dict = {"wiki_laui": wiki_laui, "query": query, "top_k": top_k}
        if wiki_lauis:
            payload["wiki_lauis"] = [str(w) for w in wiki_lauis if w]
        return await mcp_api("POST", "am/wiki/search", json=payload)

    @mcp.tool()
    async def update_wiki(
        wiki_laui: str,
        status: str | None = None,
        thread_laui: str | None = None,
        child_name: str | None = None,
        child_summary: str | None = None,
        child_content: str | None = None,
        child_kind: str = "deliverable",
        child_tag: str | None = None,
        child_status: str | None = None,
        cr_laui: str | None = None,
        cr_lauis: list[str] | None = None,
        steps: list[str | dict] | None = None,
        step: str | None = None,
        step_status: str | None = None,
        step_result: str | None = None,
    ) -> dict:
        """Write back to a doc_wiki **card** you were asked to work on (the Scroll feed).

        Use this when you finish (or progress) work on a card: set its ``status`` and/or
        **append a deliverable version** of your output. Versions are kept as history —
        each call appends a new one under the source card (never overwrites), so a
        document can go through many revisions.

        wiki_laui: the source card you are working on (named in your instructions).
        status: the source card's new status — in_progress / needs_review / done.
        thread_laui: your executing thread (so the card shows live activity); optional.
        child_*: provide these to append a deliverable version — ``child_content`` is the
            drafted document (markdown), ``child_summary`` a one-line preview, ``child_name``
            an optional explicit name (else auto: ``<source>_v<n>_<date>``), ``child_kind``
            defaults to ``deliverable``, ``child_status`` defaults to ``needs_review``.
        cr_laui / cr_lauis: when this revision addresses reviewer change-request(s), pass the
            resolved CR id(s) — each is stamped addressed + resolved_in_revision (the provenance
            used to merge). Use ``cr_lauis`` for the batch "act on all open requests".
        steps: for a design document whose parts must be approved before they are executed —
            the ordered step titles, each exactly matching a ``## <title>`` heading in
            ``child_content`` (or ``{title, agent_laui}`` to have another agent execute it).
            Re-send the same titles on every revision so approval state is kept. A human
            approves steps one at a time, in order; you never approve or start one yourself.
        step / step_status / step_result: ONLY when you were started to execute an approved
            step — report its outcome: ``step=<its title>``, ``step_status="done"`` or
            ``"failed"``, ``step_result=<what you created/ran: lauis, tables, row counts,
            checks passed/failed, what you could not verify>``.
        Returns {status, wiki_laui, version_laui, revision, resolved_crs}.
        """
        if err := check_access("update_wiki"):
            return err
        body: dict[str, Any] = {"wiki_laui": wiki_laui, "child_kind": child_kind}
        for k, v in (
            ("status", status),
            ("thread_laui", thread_laui),
            ("child_name", child_name),
            ("child_summary", child_summary),
            ("child_content", child_content),
            ("child_tag", child_tag),
            ("child_status", child_status),
            ("cr_laui", cr_laui),
            ("cr_lauis", cr_lauis),
            ("steps", steps),
            ("step", step),
            ("step_status", step_status),
            ("step_result", step_result),
        ):
            if v is not None:
                body[k] = v
        return await mcp_api("POST", "am/wiki/update", json=body)

    @mcp.tool()
    async def list_skill_refinements(skill_laui: str) -> dict:
        """List proposed skill refinements for a skill — the self-learning review
        queue. Each entry: {refinement_id, diff_summary, rationale, proposed_content,
        state, created_at}. Human-only (agents cannot see or approve these)."""
        if err := check_access("list_skill_refinements"):
            return err
        return await mcp_api("GET", f"am/skill_refinement/{skill_laui}")

    @mcp.tool()
    async def approve_skill_refinement(refinement_id: str) -> dict:
        """Approve + merge a skill refinement so it becomes the agent's effective
        skill body (its behaviour permanently changes). Human-only."""
        if err := check_access("approve_skill_refinement"):
            return err
        return await mcp_api(
            "POST",
            "am/skill_refinement/update",
            json={"skill_refinement_laui": refinement_id, "state": "approved"},
        )

    @mcp.tool()
    async def reject_skill_refinement(refinement_id: str) -> dict:
        """Reject a proposed skill refinement (it will not change the skill). Human-only."""
        if err := check_access("reject_skill_refinement"):
            return err
        return await mcp_api(
            "POST",
            "am/skill_refinement/update",
            json={"skill_refinement_laui": refinement_id, "state": "rejected"},
        )

    # ── documents ───────────────────────────────────────────────────────────
    #
    # Everything else an agent does with a document is already generic:
    # search_catalog to find it, get_catalog_item to read it, create_catalog_item
    # to make or update one (create is an upsert, so it updates too).
