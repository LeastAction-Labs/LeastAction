from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_mongo import PydanticObjectId
from src.common.types import LAUI
from src.core.am.transcript.schema import Transcript, TranscriptProjection


class ThreadState(str, Enum):
    SCHEDULED = "scheduled"
    RUNNING = "running"
    SUSPENDED = "suspended"
    IDLE = "idle"
    AWAITING_HANDOVER = "awaiting_handover"
    COST_HALTED = "cost_halted"
    # Out of turns / tool-call budget, parked mid-run awaiting a raise-or-stop
    # decision. The graph is NOT abandoned — "continue" resumes this same graph
    # so any tool call the model already emitted still executes.
    LIMIT_HALTED = "limit_halted"
    CANCELLED = "cancelled"
    ERROR = "error"
    SUCCESS = "success"


# A worker is running (or is about to run) a turn for the thread, so it will
# drain queued pushes itself — at its next model call (PushInjectMiddleware) or
# in its end-of-run drain.
LIVE_STATES = (
    ThreadState.RUNNING,
    ThreadState.SCHEDULED,
    ThreadState.SUSPENDED,
)


class ThreadBase(BaseModel):
    agent_task_laui: PydanticObjectId
    calling_user_laui: PydanticObjectId | None = None
    source_wiki_laui: PydanticObjectId | None = None
    # the doc_wiki card this conversation is about — lets a card list ALL
    # its threads (across agents) for the Chat sub-tabs.
    source_wiki_lauis: list[PydanticObjectId] = Field(default_factory=list)
    # a  batched thread works on several cards at once — every card in this list
    # also surfaces the thread in its Chat sub-tabs (see list_threads_for_wiki).
    state: ThreadState = ThreadState.SCHEDULED
    total_cost_usd: float = 0.0
    turn_index: int = 0
    cancel_requested: bool = False
    # Bumped every ~15s by the engine while a run is live; a running
    # thread whose heartbeat goes stale is reconciled to ERROR on read
    # (worker SIGKILLed / crashed with no chance to update state).
    skill_lauis: list[PydanticObjectId] = Field(default_factory=list)
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
    limit_extra_runs: int = 0
    limit_extra_tool_calls: int = 0
    cost_ceiling_waived: bool = False
    title: str = ""


class CreateThread(ThreadBase):
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_heartbeat: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime | None = None


class CreateThreadInDB(ThreadBase):
    pass


class UpdateThread(BaseModel):
    laui: PydanticObjectId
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


class Thread(CreateThread):
    laui: LAUI


class ThreadProjection(BaseModel):
    model_config = ConfigDict(extra="allow")
    laui: LAUI


class ThreadFilter(BaseModel):
    source_wiki_laui: PydanticObjectId | None = None
    state: ThreadState | None = None
    agent_task_laui: PydanticObjectId | None = None
    calling_user_laui: PydanticObjectId | None = None


class ThreadEnhanced(Thread):
    turns: list[TranscriptProjection] = Field(default_factory=list)
