from pydantic import BaseModel
from pydantic_mongo import PydanticObjectId

from src.core.am.skill_refinement.schema import RefinementState, UpdateSkillRefinement


class RefineSkillRequest(BaseModel):
    skill_laui: PydanticObjectId
    section_to: str
    section_from: str = ""
    reason: str = ""
    source_session_id: str | None = None
    source_agent_task_laui: PydanticObjectId | None = None


class UpdateSkillRefinementRequest(BaseModel):
    skill_refinement_laui: PydanticObjectId
    state: RefinementState
