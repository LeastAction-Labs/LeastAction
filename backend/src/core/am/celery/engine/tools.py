# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Tool bridge: MCP tools + AM's builtin registry -> LangChain ``StructuredTool``.

Every tool an agent can see is named and allowlisted through the same
``ToolGrant`` shape regardless of source (``mcp`` or ``builtin``) — a tool not
present in the allowlist is never constructed, so it is never offered to the
model at all (not merely refused at call time).
"""

import asyncio
import ast
import hashlib
import json
import operator as _op
import re
from collections.abc import Awaitable, Callable
from typing import Any

from attr import dataclass
import httpx
from langchain_core.tools import StructuredTool

from src.core.am.config import AMConfig
from src.core.am.mcp.client import AMMCPClient
from src.core.am.celery.schema import ToolGrant
from src.common.logger.logger import log_error
from src.core.celery.client import APIClient

# ``on_tool_event`` callback shape: (kind, name, payload) -> Awaitable[None].
# kind is "call" (before dispatch) or "result" (after). Used by the deep engine
# to mirror tool activity into the transcript as it happens, independent of the
# LangGraph astream update (belt-and-braces — a tool that raises still gets a
# result event because the wrapper always emits one in `finally`).
OnToolEvent = Callable[[str, str, dict], Awaitable[None]]


@dataclass
class ToolGuard:
    """Run-scoped guards applied around every tool call (both sources).

    Because a subagent executes as one blocking ``.ainvoke()`` inside the
    parent's ``task`` tool, the tool wrapper is the only place a cancel/cost
    signal or a steering nudge can reach a subagent mid-run — the parent's
    astream loop yields nothing while a subagent works.

    - ``timeout``: per-tool-call wall clock; a timed-out tool returns an error
      string to the model (never raises), so the run continues.
    - ``should_abort``: returns a reason string when the run should stop
      (user cancel / cost ceiling); the tool is skipped and the model is told
      to wrap up. Cooperative — the hard path is task cancellation upstream.
    - ``pending_note``: returns a note to append to results while user pushes
      are queued, nudging a busy subagent to hand control back to the lead.
    """

    def __init__(
        self,
        timeout: float | None = None,
        should_abort: Callable[[], str | None] | None = None,
        pending_note: Callable[[], str | None] | None = None,
    ) -> None:
        self.timeout = timeout
        self.should_abort = should_abort
        self.pending_note = pending_note


# How many times an IDENTICAL result is served in full before it is collapsed to
# a one-line pointer, and how many distinct call signatures are remembered.
_REPEAT_LIMIT = 2
_REPEAT_MEMO_MAX = 32

# Per-call identifiers every AM tool result carries. They differ on every call by
# construction, so hashing them makes two responses that are otherwise the same
# text look like progress and the repeat guard never fires — which is exactly how
# an agent re-sent one failing write twelve times with the guard installed and
# watching. Stripped before the digest, not from the
# result itself: the model still receives the real session_id it needs to fetch
# logs with.
_VOLATILE_FIELDS = re.compile(r'"(?:session_id|request_id|trace_id)"\s*:\s*"[^"]*"')

# Reserved memo key holding the run's count of distinct results seen so far —
# the "is anything new still arriving?" signal _collapse_repeat gates on. Not a
# valid tool signature (those are "name|{json}"), so it cannot collide.
_NOVEL_KEY = "\x00novel"


def _collapse_repeat(name: str, kwargs: dict, result: str, memo: dict) -> str:
    """Collapse a tool response the model has already been given verbatim.

    Agents fall into read-loops: observed live, one QA delegation alternated
    ``get_section_text`` and ``get_catalog_item`` with byte-identical arguments
    32 times each and made ZERO writes. Each repeat re-appended the same payload
    to its context, so the model got steadily more confused and repeated more —
    the loop fed itself until the tool budget died.

    The trigger is deliberately the RESULT, not the arguments: a call whose
    answer changed is real progress and is never touched, so re-reading a
    document the agent just edited keeps working normally. Only a response
    provably identical to one already in the
    model's context is suppressed — it cannot convey new information by
    definition, so replacing it costs nothing and reclaims the context. Identical
    here means identical apart from the per-call ids in ``_VOLATILE_FIELDS``.

    A repeat is only suppressed when the run is STALLED — when nothing else has
    come back new since the last time this exact call was made. Repetition alone
    does not mean stuck: an agent walking 126 sections of a document answers the
    empty ones identically every time, punctuated by a genuinely new section each
    turn, and that is a healthy loop doing its job. Collapsing those told a run on
    section 3 of 126 to "state your conclusion if there is nothing left to do" —
    advice that, followed, ends the run and strands the user on a half-done
    document. The alternating 32-call read-loop this guard was built for stays
    caught, because there NOTHING new arrives between the repeats.

    The call itself always runs; this only rewrites what comes back.
    """
    try:
        sig = f"{name}|{json.dumps(kwargs, sort_keys=True, default=str)}"
    except Exception:  # noqa: BLE001 — an unserialisable arg just opts out
        return result
    stable = _VOLATILE_FIELDS.sub("", result)
    digest = hashlib.sha1(stable.encode("utf-8", "replace")).hexdigest()  # noqa: S324
    novel = memo.get(_NOVEL_KEY, 0)
    prev = memo.get(sig)
    if prev is not None and prev["digest"] == digest:
        prev["n"] += 1
        # Nothing new has come back since this same call last ran => stalled.
        stalled = prev["novel"] == novel
        prev["novel"] = novel
        if prev["n"] > _REPEAT_LIMIT and stalled:
            return (
                f"[{name} returned exactly what it returned on your previous "
                f"{prev['n'] - 1} identical calls, so the response is omitted here to "
                "protect your context. You ALREADY HAVE this data — re-reading it "
                "cannot tell you anything new, and repeating it is why you are not "
                "finishing. Do not call this again with these arguments. Take the "
                "next real ACTION now (record/write your result), or state your "
                "conclusion if there is nothing left to do.]"
            )
        return result
    # A result not seen before under this signature IS new information — it is
    # what "stalled" is measured against above.
    memo[sig] = {"digest": digest, "n": 1, "novel": novel}
    memo[_NOVEL_KEY] = novel + 1
    if len(memo) > _REPEAT_MEMO_MAX:
        # dicts keep insertion order — drop the oldest, never the counter.
        oldest = next(k for k in memo if k != _NOVEL_KEY)
        memo.pop(oldest)
    return result


async def _guarded_call(
    name: str,
    dispatch: Callable[[], Awaitable[Any]],
    on_tool_event: OnToolEvent,
    guard: "ToolGuard | None",
    kwargs: dict,
    repeats: dict | None = None,
) -> str:
    """Shared dispatch shell: abort check → (timed) call → repeat collapse →
    nudge suffix, always emitting call/result events so the transcript stays
    truthful."""
    if guard is not None and guard.should_abort is not None:
        reason = guard.should_abort()
        if reason:
            msg = (
                f"Run halted ({reason}). Do not make further tool calls; "
                "return your final answer now from the work already done."
            )
            await on_tool_event("call", name, {"args": kwargs, "blocked": True})
            await on_tool_event("result", name, {"args": kwargs, "result": msg})
            return msg
    await on_tool_event("call", name, {"args": kwargs})
    result = ""
    try:
        if guard is not None and guard.timeout:
            # shield: on timeout we abandon the result instead of cancelling the
            # in-flight call — the MCP client multiplexes one session, and
            # cancelling inside it could desync every later call on this run.
            inner = asyncio.ensure_future(dispatch())
            try:
                out = await asyncio.wait_for(asyncio.shield(inner), timeout=guard.timeout)
            except TimeoutError:
                inner.add_done_callback(
                    lambda t: t.exception() if not t.cancelled() else None  # swallow late failures
                )
                out = (
                    f"Tool '{name}' timed out after {guard.timeout:g}s. The operation "
                    "may still be running server-side; try a different approach or a "
                    "smaller request."
                )
        else:
            out = await dispatch()
        result = str(out)
        if repeats is not None:
            result = _collapse_repeat(name, kwargs, result, repeats)
        if guard is not None and guard.pending_note is not None:
            note = guard.pending_note()
            if note:
                result = f"{result}\n\n{note}"
        return result
    except Exception as e:  # noqa: BLE001 — surface the failure text as the result
        result = f"Tool error: {e}"
        raise
    finally:
        await on_tool_event("result", name, {"args": kwargs, "result": result})


def _constraint_violation(name: str, value: Any, constraint: dict[str, Any]) -> str | None:
    if "const" in constraint and value != constraint["const"]:
        return f"{name} must be {constraint['const']!r} for this agent."
    if "enum" in constraint and value not in constraint["enum"]:
        return f"{name} must be one of {constraint['enum']} for this agent."
    if "max" in constraint:
        try:
            if float(value) > float(constraint["max"]):
                return f"{name} must be <= {constraint['max']} for this agent."
        except (TypeError, ValueError):
            pass
    if "min" in constraint:
        try:
            if float(value) < float(constraint["min"]):
                return f"{name} must be >= {constraint['min']} for this agent."
        except (TypeError, ValueError):
            pass
    if "prefix" in constraint and not str(value).startswith(str(constraint["prefix"])):
        return f"{name} must start with {constraint['prefix']!r} for this agent."
    return None


def _check_constraints(args: dict, param_constraints: dict[str, dict] | None) -> str | None:
    """Returns an error string for the model if ``args`` violates a constraint,
    else None. Enforced in the wrapper — never trusts the model to have read it."""
    if not param_constraints:
        return None
    for pname, constraint in param_constraints.items():
        if pname not in args:
            continue
        violation = _constraint_violation(pname, args[pname], constraint)
        if violation:
            return violation
    return None


def _mcp_tool_factory(
    mcp: AMMCPClient,
    name: str,
    grant: ToolGrant,
    on_tool_event: OnToolEvent,
    guard: ToolGuard | None = None,
    repeats: dict | None = None,
):
    async def _call(**kwargs: Any) -> str:
        violation = _check_constraints(kwargs, grant.param_constraints)
        if violation:
            await on_tool_event("call", name, {"args": kwargs, "blocked": True})
            return f"Rejected: {violation}"
        return await _guarded_call(
            name, lambda: mcp.call(name, kwargs), on_tool_event, guard, kwargs, repeats
        )

    return _call


def _safe_eval_expr(node: ast.AST) -> float:
    ops = {
        ast.Add: _op.add,
        ast.Sub: _op.sub,
        ast.Mult: _op.mul,
        ast.Div: _op.truediv,
        ast.Pow: _op.pow,
        ast.Mod: _op.mod,
        ast.USub: _op.neg,
        ast.UAdd: _op.pos,
    }
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in ops:
        return ops[type(node.op)](_safe_eval_expr(node.left), _safe_eval_expr(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
        return ops[type(node.op)](_safe_eval_expr(node.operand))
    raise ValueError("unsupported expression")


async def _calculator(expression: str) -> str:
    try:
        tree = ast.parse(expression, mode="eval")
        return str(_safe_eval_expr(tree.body))
    except Exception as e:
        return f"Could not evaluate {expression!r}: {e}"


_CALCULATOR_SCHEMA = {
    "type": "object",
    "properties": {
        "expression": {
            "type": "string",
            "description": "An arithmetic expression, e.g. '3 * (4 + 5)'.",
        }
    },
    "required": ["expression"],
}


_WEB_SEARCH_NOT_CONFIGURED = (
    "web_search is not configured for this deployment. Ask an admin to set a search "
    "provider (am.web_search_provider) and its API key to enable it."
)

_WEB_SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "max_results": {"type": "integer", "default": 5},
    },
    "required": ["query"],
}


def _format_web_results(results: list[dict[str, Any]]) -> str:
    """Render a provider-normalised result list (title/url/content dicts) into a
    compact, model-friendly block. Empty list -> an explicit no-results note."""
    if not results:
        return "No results found."
    lines: list[str] = []
    for i, r in enumerate(results, 1):
        title = str(r.get("title") or "").strip() or "(untitled)"
        url = str(r.get("url") or "").strip()
        snippet = " ".join(str(r.get("content") or "").split())
        if len(snippet) > 500:
            snippet = snippet[:500] + "…"
        block = f"{i}. {title}\n   {url}"
        if snippet:
            block += f"\n   {snippet}"
        lines.append(block)
    return "\n".join(lines)


async def _search_tavily(cfg: AMConfig, query: str, max_results: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": cfg.web_search_api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            },
        )
        resp.raise_for_status()
        data = resp.json()
    return [
        {"title": r.get("title"), "url": r.get("url"), "content": r.get("content")}
        for r in (data.get("results") or [])
    ]


async def _search_serper(cfg: AMConfig, query: str, max_results: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": cfg.web_search_api_key, "Content-Type": "application/json"},
            json={"q": query, "num": max_results},
        )
        resp.raise_for_status()
        data = resp.json()
    return [
        {"title": r.get("title"), "url": r.get("link"), "content": r.get("snippet")}
        for r in (data.get("organic") or [])[:max_results]
    ]


async def _search_duckduckgo(_cfg: AMConfig, query: str, max_results: int) -> list[dict[str, Any]]:
    # ddgs scrapes DuckDuckGo's HTML/lite endpoints — free and keyless, but it
    # rate-limits hard from datacenter IPs (raises DDGSException / 202) and is
    # a sync library, so run it off the event loop. The generic handler in
    # `_web_search` turns any raise here into a clean error string for the model.
    from ddgs import DDGS

    def _run() -> list[dict[str, Any]]:
        with DDGS() as ddgs:
            return list(ddgs.text(query, max_results=max_results))

    raw = await asyncio.to_thread(_run)
    return [{"title": r.get("title"), "url": r.get("href"), "content": r.get("body")} for r in raw]


_WEB_SEARCH_PROVIDERS: dict[
    str, Callable[[AMConfig, str, int], Awaitable[list[dict[str, Any]]]]
] = {
    "tavily": _search_tavily,
    "serper": _search_serper,
    "duckduckgo": _search_duckduckgo,
}

# Providers that need no API key (the "not configured" guard skips the key check
# for these).
_KEYLESS_PROVIDERS = {"duckduckgo"}


def _web_search_factory(cfg: AMConfig):
    """Builds the web_search callable bound to the install's configured provider.
    Returns the 'not configured' notice when no provider/key is set, and reports
    a clean error string (never raises) so a provider outage can't fail a turn."""

    async def _web_search(query: str, max_results: int = 5) -> str:
        provider = cfg.web_search_provider
        search = _WEB_SEARCH_PROVIDERS.get(provider)
        needs_key = provider not in _KEYLESS_PROVIDERS
        if not provider or search is None or (needs_key and not cfg.web_search_api_key):
            return _WEB_SEARCH_NOT_CONFIGURED
        try:
            max_results = max(1, min(int(max_results or 5), 10))
        except (TypeError, ValueError):
            max_results = 5
        try:
            results = await search(cfg, query, max_results)
        except httpx.HTTPStatusError as e:
            log_error(
                "am",
                "engine.tools",
                "web_search",
                f"provider={provider} status={e.response.status_code}",
            )
            return f"web_search failed: {provider} returned HTTP {e.response.status_code}."
        except Exception as e:
            log_error("am", "engine.tools", "web_search", f"provider={provider}: {e}")
            return f"web_search failed: {e}"
        return _format_web_results(results)

    return _web_search


# AM's own tool registry — capabilities not routed through the MCP server.
# Each entry: {"description", "input_schema", "coroutine_factory"}. The
# coroutine_factory takes (on_tool_event, cfg, guard, repeats) and returns the async
# callable LangChain will invoke; keeps the activity-mirroring hook and the
# repeat collapse uniform with MCP tools even though builtins don't go through
# AMMCPClient.call.
BUILTIN_TOOLS: dict[str, dict[str, Any]] = {
    "calculator": {
        "description": "Evaluate a basic arithmetic expression (+ - * / ** %).",
        "input_schema": _CALCULATOR_SCHEMA,
        "coroutine_factory": lambda on_tool_event, _cfg, guard=None, repeats=None: _wrap_builtin(
            "calculator", _calculator, on_tool_event, guard, repeats
        ),
    },
    "web_search": {
        "description": "Search the web for current information.",
        "input_schema": _WEB_SEARCH_SCHEMA,
        "coroutine_factory": lambda on_tool_event, cfg, guard=None, repeats=None: _wrap_builtin(
            "web_search", _web_search_factory(cfg), on_tool_event, guard, repeats
        ),
    },
}


def _wrap_builtin(
    name: str,
    fn: Callable,
    on_tool_event: OnToolEvent,
    guard: ToolGuard | None = None,
    repeats: dict | None = None,
):
    async def _call(**kwargs: Any) -> str:
        async def _dispatch() -> Any:
            out = fn(**kwargs)
            if hasattr(out, "__await__"):
                out = await out
            return out

        return await _guarded_call(name, _dispatch, on_tool_event, guard, kwargs, repeats)

    return _call


async def _noop_on_tool_event(_kind: str, _name: str, _payload: dict) -> None:
    return None


async def make_langchain_tools(
    mcp: AMMCPClient,
    grants: list[ToolGrant] | None,
    api_client: APIClient,
    on_tool_event: OnToolEvent | None = None,
    cfg: AMConfig | None = None,
    guard: ToolGuard | None = None,
    user_token: str | None = None,
    team_laui: str | None = None,
) -> list[StructuredTool]:
    """Build the model-facing tool list for one agent (parent or subagent).

    ``grants=None`` means "all MCP tools" (the legacy engine's behaviour,
    minus AM self-tools, which ``AMMCPClient`` already strips). An explicit
    ``grants`` list is a hard allowlist by name across BOTH sources (MCP +
    ``BUILTIN_TOOLS``) — a name not in it is never constructed. ``cfg`` supplies
    install config to config-driven builtins (e.g. web_search's provider/key);
    when omitted a fresh ``AMConfig`` is loaded. ``guard`` applies run-scoped
    per-call guards (timeout / cancel / steering nudge) to every tool.
    Granted ``gdrive__/gsheets__/gdocs__`` names come from Google's MCP servers,
    authorized by ``team_laui``'s Drive connection (see ``engine.google_workspace``).
    """
    event_cb = on_tool_event or _noop_on_tool_event
    cfg = cfg or AMConfig()
    by_name: dict[str, ToolGrant] = {g.name: g for g in (grants or [])}

    # One repeat memo per agent, shared by all of ITS tools (see
    # _collapse_repeat). Scoped here rather than run-wide on purpose: this is
    # called once per agent, so a subagent's loop is judged against its own
    # history and never against the lead's or a sibling's.
    repeats: dict = {}

    out: list[StructuredTool] = []

    mcp_tools = await mcp.tools_for_model()
    for t in mcp_tools:
        name = t["name"]
        if grants is not None and name not in by_name:
            continue
        grant = by_name.get(name, ToolGrant(name=name))
        out.append(
            StructuredTool(
                name=name,
                description=t.get("description", ""),
                args_schema=t.get("input_schema") or {"type": "object", "properties": {}},
                coroutine=_mcp_tool_factory(mcp, name, grant, event_cb, guard, repeats),
            )
        )

    for name, spec in BUILTIN_TOOLS.items():
        if grants is not None and name not in by_name:
            continue
        out.append(
            StructuredTool(
                name=name,
                description=spec["description"],
                args_schema=spec["input_schema"],
                coroutine=spec["coroutine_factory"](event_cb, cfg, guard, repeats),
            )
        )

    if user_token:
        from src.core.am.celery.engine.google_workspace import google_tools

        out += await google_tools(
            user_token, api_client, team_laui, grants, event_cb, guard, repeats
        )

    return out


#: Tools DEEPAGENTS installs on every agent regardless of its allowlist: a
#: filesystem, a shell, a todo list and the subagent dispatcher. Useful for a
#: coding agent, nothing an agent_task's granted tools cannot already do, and
#: about 2,700 tokens of schema on every model call. Distinct from
#: ``BUILTIN_TOOLS`` above, which is AM's own registry of grantable tools.
DEEPAGENT_BUILTINS = frozenset(
    {
        "ls",
        "read_file",
        "write_file",
        "edit_file",
        "glob",
        "grep",
        "execute",
        "write_todos",
        "task",
    }
)


def builtin_exclusion_middleware(grants: Any, has_subagents: bool):
    """Middleware hiding every built-in the agent was not actually granted.

    An allowlist is the item's statement of what this agent may do — keeping a
    capability OUT of it, rather than asking the skill not to call it, is what
    makes the limit real. Without this the engine then
    hands that same agent a text editor, a shell and a subagent dispatcher.

    ``task`` survives when the agent has compiled subagents, because then it is
    the agent's own configured capability rather than a default. An agent with
    no allowlist at all is left alone: it has asked for no limit.
    """
    names = {
        n
        for g in (grants or [])
        if (n := (g.get("name") if isinstance(g, dict) else getattr(g, "name", None)))
    }
    if not names:
        return None
    excluded = DEEPAGENT_BUILTINS - names
    if has_subagents:
        excluded -= {"task"}
    if not excluded:
        return None
    from deepagents.middleware._tool_exclusion import _ToolExclusionMiddleware

    return _ToolExclusionMiddleware(excluded=frozenset(excluded))
