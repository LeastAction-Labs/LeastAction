# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM agent middlewares (parent + subagent), built on langchain's middleware API.

Two concerns live here:

* **Tool-call budgets** (``budget_middlewares``): a per-run tool-call ceiling
  that degrades gracefully — when the budget is exhausted the model's blocked
  tool calls get an error ToolMessage and the model is expected to produce its
  final answer from the work already done (``ToolCallLimitMiddleware`` with
  ``exit_behavior="continue"``). A ``ModelCallLimitMiddleware`` backstop ends
  the run with a synthetic final message if the model keeps trying anyway, so a
  budget overrun can never raise or strand a thread. The live "used X of N"
  line is appended to the system prompt each model call so the agent can plan.

* **Mid-run steering** (``PushInjectMiddleware``): drains queued chat pushes
  before every parent model call and injects them as user messages, so a
  message sent while the agent (or one of its subagents) is working is picked
  up at the next model step instead of waiting for the run to finish.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    ToolCallLimitMiddleware,
)
from langchain_core.messages import HumanMessage

# Sent to the model with the running count each model call. Kept short — it is
# re-appended (not accumulated) on every call via request.override.
_BUDGET_LINE = (
    "Tool-call budget: you have used {used} of {budget} tool calls this run. "
    "Plan your remaining work accordingly. If the budget runs out, immediately "
    "produce your best final answer from the work already done — do not "
    "apologize or stall."
)


class ToolBudgetPromptMiddleware(AgentMiddleware):
    """Appends a live tool-call budget line to the system prompt each model
    call, reading the run counter maintained by ``ToolCallLimitMiddleware``
    (state key ``run_tool_call_count["__all__"]``)."""

    def __init__(self, budget: int) -> None:
        super().__init__()
        self.budget = int(budget)

    def _line(self, request: ModelRequest) -> str:
        used = (request.state.get("run_tool_call_count") or {}).get("__all__", 0)
        return _BUDGET_LINE.format(used=used, budget=self.budget)

    def _with_budget(self, request: ModelRequest) -> ModelRequest:
        prompt = request.system_prompt or ""
        line = self._line(request)
        return request.override(system_prompt=f"{prompt}\n\n{line}" if prompt else line)

    def wrap_model_call(self, request: ModelRequest, handler: Callable) -> Any:
        return handler(self._with_budget(request))

    async def awrap_model_call(self, request: ModelRequest, handler: Callable) -> Any:
        return await handler(self._with_budget(request))


def budget_middlewares(budget: int) -> list[AgentMiddleware]:
    """The graceful tool-call-budget stack for one agent (parent or subagent).

    ``run_limit`` (not ``thread_limit``) on both limiters: each run/delegation
    gets a fresh budget, and the counters are private+untracked state so parent
    and subagent counts never cross-contaminate. The model-call backstop is
    ``2*budget + 6``: a well-behaved run does ~1 model call per tool round plus
    a final answer, so the backstop only fires on a model that keeps emitting
    blocked tool calls after the budget is gone — and even then it ends with a
    synthetic final message rather than raising.
    """
    budget = max(1, int(budget))
    return [
        ToolCallLimitMiddleware(run_limit=budget, exit_behavior="continue"),
        ModelCallLimitMiddleware(run_limit=2 * budget + 6, exit_behavior="end"),
        ToolBudgetPromptMiddleware(budget),
    ]


def budget_prompt_paragraph(budget: int) -> str:
    """Static system-prompt paragraph telling an agent its budget up front, so
    it can plan before the first tool call (the live counter line from
    ``ToolBudgetPromptMiddleware`` keeps it updated per call)."""
    return (
        f"You have a budget of {budget} tool calls for this task. Plan your "
        "approach to fit inside it. If the budget is exhausted before you are "
        "done, stop calling tools and return your best answer from the work "
        "completed so far — a partial answer is always better than none."
    )


class PushInjectMiddleware(AgentMiddleware):
    """Parent-agent-only: before each model call, drain any queued mid-run chat
    pushes and inject them as user messages so the lead reacts to them live.

    ``drain`` returns-and-clears queued prompts (ThreadManager.drain_pushes);
    ``on_injected`` records each prompt as a USER transcript turn so the UI's
    optimistic bubble reconciles. Only the parent gets this middleware — a
    push is addressed to the lead agent, never to a subagent.
    """

    def __init__(
        self,
        drain: Callable[[], Awaitable[list[str]]],
        on_injected: Callable[[str], Awaitable[None]],
    ) -> None:
        super().__init__()
        self._drain = drain
        self._on_injected = on_injected

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        try:
            pushes = await self._drain()
        except Exception:  # noqa: BLE001 — a push-transport hiccup must not fail the run
            return None
        if not pushes:
            return None
        for p in pushes:
            await self._on_injected(p)
        return {"messages": [HumanMessage(content=p) for p in pushes]}
