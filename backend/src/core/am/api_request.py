from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator
from pydantic_mongo import PydanticObjectId

from src.common.exceptions import ConflictError
from src.core.am.thread.schema import Thread, ThreadState


class Decision(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


class RunAgentTaskRequest(BaseModel):
    agent_task_laui: PydanticObjectId
    prompt: str | None = None
    thread_laui: PydanticObjectId | None = None  # resume an existing thread
    source_wiki_laui: PydanticObjectId | None = None  # the doc_wiki card this thread works on
    # Batched routing: a thread that works on several cards at once (e.g. the post-sync
    # LeastActionInvokeAgent action). Every listed card surfaces this thread in its Chat tabs.
    source_wiki_lauis: list[PydanticObjectId] = Field(default_factory=list)
    cost_decision: Decision | None = None
    approval_decision: Decision | None = None
    limit_decision: Decision | None = None
    message: str | None = None
    extra_turns: int = 1
    extra_tool_calls: int = 1

    @model_validator(mode="after")
    def validate_decisions(self):
        if sum(
            [
                bool(self.cost_decision),
                bool(self.approval_decision),
                bool(self.limit_decision)
            ]
        ) > 1:
            raise ValidationError(
                "only one of the decisions can be passed in a single request"
            )
        return self

    @property
    def decision_field_passed(self) -> bool:
        if self.cost_decision or self.approval_decision or self.limit_decision:
            return True
        return False

    def verify_decision_fields(self, thread: Thread):
        if self.approval_decision:
            if thread.state != ThreadState.AWAITING_HANDOVER:
                raise ConflictError("thread is not awaiting a decision")
            if not thread.pending_approvals:
                raise ConflictError("no pending approvals on this thread")
        if self.cost_decision:
            if thread.state != ThreadState.COST_HALTED:
                raise ConflictError("thread is not halted on a cost limit")
        if self.limit_decision:
            if thread.state != ThreadState.LIMIT_HALTED:
                raise ConflictError("thread is not halted on a run limit")


class AgentProvider(str, Enum):
    ANTHROPIC = "anthropic"


class CreateAgentTaskRequest(BaseModel):
    """What the Agent Explorer "Create agent" dialog sends."""

    name: str
    description: str | None = None
    team_laui: PydanticObjectId
    provider: AgentProvider = AgentProvider.ANTHROPIC
    individual: bool = False
    skill_laui: str
    skill_lauis: list[str] = Field(default_factory=list)


class RunAgentTaskResponse(BaseModel):
    thread_laui: PydanticObjectId
    session_id: str | None = None
    state: ThreadState
    celery_task_id: str | None = None


class PushRequest(BaseModel):
    thread_laui: PydanticObjectId
    prompt: str


class PushResponse(BaseModel):
    thread_laui: PydanticObjectId
    pushed: bool
    dispatched: bool


class UpdateThreadRequest(BaseModel):
    thread_laui: PydanticObjectId
    source_wiki_lauis: list[PydanticObjectId] | None = None
    state: ThreadState | None = None
    cancel_requested: bool | None = None
    pending_approvals: list[dict[str, Any]] | None = None
    error: str | None = None
    limit_extra_runs: int | None = None
    limit_extra_tool_calls: int | None = None
    cost_ceiling_waived: bool | None = None
    turn_index: int | None = None
    total_cost_usd: float | None = None
    title: str | None = None
    last_heartbeat: datetime | None = None
    skill_lauis: list[PydanticObjectId] | None = None
    calling_user_laui: PydanticObjectId | None = None
    return_thread: bool = False


class GetThreadsRequest(BaseModel):
    agent_task_laui: PydanticObjectId | None = None
    wiki_laui: PydanticObjectId | None = None
