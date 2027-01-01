# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""System-prompt assembly shared by the legacy and deep engines: an agent's
skills (primary + ordered list + catalog-child-linked) concatenated, plus
optional medium-term memory context. Identical to what
``AgentChatLoop.run`` built inline before the deep engine existed — kept here
so both engines stay in sync."""

from typing import Any

from src.core.am.celery.proxy.memory import MemoryProxy
from src.core.am.celery.schema import AgentRunContext
from src.core.celery.client import APIClient


async def gather_skills(
    api: APIClient,
    ctx: AgentRunContext,
    item: Any,
    agent_laui: str,
    skill_lauis: list[str] | None = None,
) -> list[dict]:
    """The agent's skills — {laui, name, content, learning_mode} — from an
    explicit ``skill_lauis`` override (used for subagent ``overrides``) or, if
    omitted, the item's own primary ``skill_laui`` + ``skill_lauis`` + any
    catalog-child-linked skills, de-duped in that order. ``agent_laui`` is the
    laui of ``item`` itself (the parent's ``ctx.agent_task_laui`` for the
    parent; the referenced laui for a subagent) — used to look up child-linked
    skills without assuming ``item`` carries its own laui."""
    lauis: list[str] = []
    if skill_lauis is not None:
        lauis = [str(sl) for sl in skill_lauis if sl]
    else:
        primary = getattr(item, "skill_laui", None)
        if primary:
            lauis.append(str(primary))
        for sl in getattr(item, "skill_lauis", None) or []:
            if sl and str(sl) not in lauis:
                lauis.append(str(sl))
        for child in await api.list_children(ctx.user_access_token, agent_laui, "skill"):
            cl = child.get("laui")
            if cl and str(cl) not in lauis:
                lauis.append(str(cl))

    skills: list[dict] = []
    for sl in lauis:
        try:
            sk = await api.get_item(ctx.user_access_token, sl, ctx.session_id)
        except Exception:
            continue
        skills.append(
            {
                "laui": sl,
                "name": getattr(sk, "name", "") or sl,
                "content": getattr(sk, "content", "") or "",
                "learning_mode": getattr(sk, "learning_mode", None) or "suggest",
            }
        )
    return skills


async def retrieve_memory_context(memory: MemoryProxy, ctx: AgentRunContext, item: Any) -> str:
    """The agent's catalog-backed memories (ai/memory), for the system prompt."""
    try:
        mems = await memory.retrieve(
            ctx.user_access_token,
            str(ctx.agent_task_laui),
            getattr(item, "parent_laui", None),
            limit=8,
        )
    except Exception:
        return ""
    return "\n".join(f"- {m.get('content', '')}" for m in mems if m.get("content"))


# Modes in which a skill can actually be changed. A `locked` skill is not worth
# naming to the agent: refine_skill on it is refused, and an id that only ever
# produces a refusal is an invitation to waste a call.
_EDITABLE_MODES = ("suggest", "auto", "auto_silent")


def build_system_prompt(skills: list[dict], memory_context: str = "") -> str:
    """Concatenate skill content (the source of truth for an agent's role/
    knowledge), name the agent's own editable skill, and append remembered
    context, if any.

    Naming the skill is what makes ``refine_skill`` usable at all: the tool
    needs the id of the skill to change, nothing else in the run carries it, and
    an id a model has not read somewhere is an id it invents.
    """
    system_prompt = "\n\n".join(s["content"] for s in skills if s.get("content"))
    editable = next(
        (
            s
            for s in skills
            if s.get("laui") and (s.get("learning_mode") or "suggest") in _EDITABLE_MODES
        ),
        None,
    )
    if editable:
        system_prompt = (
            system_prompt + "\n\n[Your own skill]\nThe instructions above are your skill "
            f'"{editable.get("name") or "skill"}", id {editable["laui"]}. When the '
            "user corrects HOW you work — a standing instruction, a rule you should "
            "have followed, a lasting correction to what you know — record it with "
            "refine_skill using that id, so the next run starts with it. Record only "
            "behaviour and knowledge that generalises: facts about the specific "
            "document or deal in front of you belong in that document, never in the "
            "skill, because every future run would inherit them."
        ).strip()
    if memory_context:
        system_prompt = (
            system_prompt + "\n\n[Remembered about the user/context]\n" + memory_context
        ).strip()
    return system_prompt


def grant_names(item: Any) -> set[str]:
    """The tool names in an agent_task's ``tool_allowlist``. Empty set means the
    item has no allowlist — i.e. no limit, not "no tools"."""
    return {
        n
        for g in (getattr(item, "tool_allowlist", None) or [])
        if (n := (g.get("name") if isinstance(g, dict) else getattr(g, "name", None)))
    }


def output_parent(item: Any) -> str | None:
    """The folder an agent's own new documents belong in — its own ``parent_laui``.

    Only for an agent explicitly granted ``create_catalog_item``: the tool needs
    a parent, nothing else in a run carries one, and an agent that cannot create
    should not be told where it would put things. An item with no allowlist is
    left alone — every agent predating this asked for no limit and gets no new
    instruction here.
    """
    names = grant_names(item)
    if "create_catalog_item" not in names:
        return None
    return str(getattr(item, "parent_laui", "") or "") or None


# What a doc_wiki's ``kind`` means to an agent that was handed its laui, and
# what to do with it. ``template_source`` is what a chat upload is stored as.
_ATTACHED_KINDS = {
    "template_source": "source document — read it with get_catalog_item, search it with search_wiki",
    "knowledge": "knowledge card — search it with search_wiki",
    "deliverable": "a previous version of the output",
}


async def attachment_context(
    ctx: AgentRunContext,
    api: APIClient,
    source_lauis: list[str] | None,
    output_parent_laui: str | None = None,
) -> str:
    """Name the documents the user attached to this conversation, with their lauis,
    and where an agent that writes a document should put it.

    The attachments are carried as ``source_wiki_lauis`` on the thread and were
    never rendered anywhere the model could see them, so an agent had to go
    looking for its own template and sources with ``search_catalog`` — the one
    tool in a document agent's set that can reach any item in the workspace, and
    the one most able to fill a contract from the wrong deal's papers. Telling it
    what it was given is what lets that tool leave the allowlist.

    ``output_parent_laui`` is the agent's own folder (its ``parent_laui``), and it
    is the only id the agent needs: ``create_catalog_item`` fills ``project_laui``
    and ``account_laui`` off that folder when they are not given. Passed only for
    agents granted ``create_catalog_item``.

    Returns "" when there is nothing to say, so the block never appears empty.
    """
    lauis = [str(s) for s in (source_lauis or []) if s]
    if not lauis and not output_parent_laui:
        return ""
    lines: list[str] = []
    for laui in lauis:
        # ponytail: one catalog GET per attachment, and /catalog/get returns the
        # stored file's bytes along with the name we actually want. Nothing of it
        # reaches the model — only name + kind below — so this costs a little
        # server memory, never context. Switch to a projected search if a thread
        # ever carries enough attachments to make the transfer matter.
        item = await api.get_item(ctx.user_access_token, laui)
        if not item:
            continue
        name = item.name
        role = _ATTACHED_KINDS.get(getattr(item, "kind", ""), "attached document")
        lines.append(f'- {laui} — "{name}" ({role})')
    if not lines and not output_parent_laui:
        return ""
    block = "[Attached to this conversation]\n"
    if lines:
        block += (
            "The user attached these documents. Their lauis are below — use them as "
            "they are written. This is the whole set: you have no tool for finding "
            "other documents, and a laui you did not read here is a laui you "
            "invented.\n" + "\n".join(lines) + "\n"
        )
    else:
        block += "Nothing is attached to this conversation.\n"
    if output_parent_laui:
        block += (
            f"\nA document you CREATE goes in parent_laui = {output_parent_laui}, "
            "exactly as written — that is the only id you need, and the create tool "
            "takes the rest from that folder. Never substitute a laui from somewhere "
            "else, and never stop to ask the user for an id.\n"
            "This is for your own output only. The documents listed above are the "
            "user's sources: read them, never write to them, and never create or "
            "modify a term sheet, cap table or draft.\n"
        )
    return block.rstrip()
