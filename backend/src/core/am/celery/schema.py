from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_mongo import PydanticObjectId


class AgentRunContext(BaseModel):
    """Everything the worker needs to run/resume a thread turn.

    Carries a short-lived ``user_access_token`` so the worker can call back into
    MW's API for catalog reads (skill, connection) exactly as core workers do.
    """

    agent_task_laui: PydanticObjectId
    thread_laui: PydanticObjectId
    session_id: str
    calling_user_laui: PydanticObjectId
    user_access_token: str
    prompt: str | None = None
    project_laui: PydanticObjectId | None = None
    account_laui: PydanticObjectId | None = None
    # Set when this run is resuming a deep-engine graph paused on a HITL
    # interrupt (Phase 3): mapping of interrupt_id -> {"type": "approve"|"reject",
    # ...}, passed to the graph as ``Command(resume=resume_payload)``.
    resume_payload: dict[str, Any] | None = None
    # Chain of ancestor agent_task_laui values (root first) — grows as a deep
    # agent's ``subagents`` config is compiled, used to detect cycles and to
    # bound delegation depth (``AMConfig.max_subagent_depth``).
    ancestry: list[str] = Field(default_factory=list)
    continue_run: bool = False
    model_config = ConfigDict(extra="allow")


class AutoApprovePost(BaseModel):
    """One entry in an agent_task's ``auto_approve_posts``: a chat group the agent may
    post to without approval (see ``src.core.am.mcp.action.auto_approve``)."""

    action_laui: str
    connection_laui: str
    channel: str  # the channel's id, not its name
    label: str | None = None  # the group's name, for people and for the agent


class ActionContext(BaseModel):
    """Per-run identity stamped onto every action the run files (built once per turn)."""

    agent_task_laui: PydanticObjectId
    user_laui: PydanticObjectId | None = None
    agent_name: str | None = None
    agent_parent_laui: PydanticObjectId | None = None
    thread_laui: PydanticObjectId | None = None
    source_wiki_laui: PydanticObjectId | None = None
    reason: str | None = None
    automation_mode: str = "manual_confirmation"
    auto_approve_posts: list[AutoApprovePost] = Field(default_factory=list)


class ToolGrant(BaseModel):
    """One entry in an agent_task's ``tool_allowlist``: a tool the agent may use,
    by name, from either the user's MCP toolset or AM's builtin registry
    (``src.core.am.celery.engine.tools.BUILTIN_TOOLS``). Absent allowlist on an item means
    "all MCP tools" (today's legacy behaviour); an explicit list means only
    these names are ever constructed for the model."""

    name: str
    requires_approval: bool = False
    # Simple per-parameter constraints enforced in the tool call wrapper before
    # dispatch, e.g. {"wiki_laui": {"const": "abc123"}, "top_k": {"max": 10}}.
    param_constraints: dict[str, dict[str, Any]] | None = None
    # When set alongside requires_approval, gates the interrupt to only the
    # calls whose args equal every entry here (all other calls to this tool
    # are auto-approved). Needed for coarse MCP tools like ``run_action`` that
    # front many underlying actions by ``action_laui`` — e.g.
    # {"action_laui": "<GmailSendReply's laui>"} approval-gates sending without
    # gating every action call. Absent = every call to this tool interrupts.
    interrupt_when: dict[str, Any] | None = None
    model_config = ConfigDict(extra="forbid")


class SubAgentOverrides(BaseModel):
    """Per-parent narrowing of a referenced subagent's own config — replaces
    (not merges) the subagent's defaults for this parent only."""

    skill_lauis: list[str] | None = None
    tool_allowlist: list[ToolGrant] | None = None
    # Per-parent tool-call budget for this delegate (wins over the subagent
    # item's own max_tool_calls).
    max_tool_calls: int | None = None
    model_config = ConfigDict(extra="forbid")


class SubAgentRef(BaseModel):
    """One entry in an agent_task's ``subagents`` config: a reference to another
    agent_task item this agent may delegate to via the deep engine's ``task``
    tool, with optional per-parent overrides."""

    laui: str
    overrides: SubAgentOverrides | None = None
    model_config = ConfigDict(extra="forbid")
