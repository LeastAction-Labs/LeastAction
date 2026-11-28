from datetime import UTC, datetime
from enum import Enum
from typing import Any
import uuid
from pydantic import BaseModel, ConfigDict, Field
from pydantic_mongo import PydanticObjectId

from src.common.types import LAUI


class Role(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"  # a tool-call activity event (what the agent is doing), display-only


class TranscriptBase(BaseModel):
    thread_laui: PydanticObjectId
    turn_index: int
    role: Role
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    content: str
    cost_usd: float = 0.0
    # Structured detail for role=TOOL activity turns, driving the nested UI: the
    # deep engine's astream mirroring attaches "kind" (tool_call, tool_result,
    # todos, subagent_start/end, approval_request/decision) and "subagent" (the
    # attributing SubAgent name, or None for the parent). Optional/absent for
    # every other role and for the legacy engine.
    meta: dict[str, Any] | None = None
    model_config = ConfigDict(extra="allow")


class CreateTranscript(TranscriptBase):
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Transcript(CreateTranscript):
    laui: LAUI


class TranscriptProjection(BaseModel):
    model_config = ConfigDict(extra="allow")
    laui: LAUI
