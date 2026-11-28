from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_mongo import PydanticObjectId
from src.common.types import LAUI


class RefinementState(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    MERGED = "merged"
    REJECTED = "rejected"


class SkillRefinementBase(BaseModel):
    target_skill_laui: PydanticObjectId
    proposed_content: str
    current_content: str | None = None
    diff_summary: str
    rationale: str
    state: RefinementState = RefinementState.PENDING
    lock_score: float = 0.0
    source_session_id: str | None = None
    source_agent_task_laui: PydanticObjectId | None = None
    reviewed_at: datetime | None = None
    reviewed_by: PydanticObjectId | None = None


class CreateSkillRefinement(SkillRefinementBase):
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CreateSkillRefinementInDB(SkillRefinementBase):
    pass


class UpdateSkillRefinement(BaseModel):
    laui: PydanticObjectId
    reviewed_by: PydanticObjectId | None = None
    state: RefinementState | None = None
    lock_score: float | None = None


class SkillRefinement(CreateSkillRefinement):
    laui: LAUI


class SkillRefinementProjection(BaseModel):
    model_config = ConfigDict(extra="allow")
    laui: LAUI


class SkillRefinementFilter(BaseModel):
    target_skill_laui: PydanticObjectId | None = None
    state: RefinementState | None = None
