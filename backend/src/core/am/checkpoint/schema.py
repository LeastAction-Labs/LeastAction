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


class CheckpointBase(BaseModel):
    thread_laui: PydanticObjectId
    turn_index: int
    state: dict


class CreateCheckpoint(CheckpointBase):
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Checkpoint(CreateCheckpoint):
    laui: LAUI


class CheckpointProjection(BaseModel):
    model_config = ConfigDict(extra="allow")
    laui: LAUI
