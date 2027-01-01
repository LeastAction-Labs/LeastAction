# left for now
from fastapi import APIRouter, Depends
from pydantic_mongo.fields import PydanticObjectId

from src.core.am.skill_refinement.api_request import (
    RefineSkillRequest,
    UpdateSkillRefinementRequest,
)
from src.core.am.skill_refinement.service import (
    SkillRefinementService,
    get_skill_refinement_service,
)
from src.core.api.utils import convert_objectid_to_str


skill_refinement_router = APIRouter()


@skill_refinement_router.get("/skill_refinement/{skill_laui}")
async def list_skill_refinements(
    skill_laui: PydanticObjectId,
    skill_refinement_service: SkillRefinementService = Depends(get_skill_refinement_service),
):
    """List proposed skill refinements (the self-learning queue, §3.6) for a skill."""
    skill_refinements = [
        s_r.model_dump() for s_r in await skill_refinement_service.get_skill_refinements(skill_laui)
    ]
    return convert_objectid_to_str({"refinements": skill_refinements})


@skill_refinement_router.post("/skill_refinement/update")
async def update_skill_refinement(
    request: UpdateSkillRefinementRequest,
    skill_refinement_service: SkillRefinementService = Depends(get_skill_refinement_service),
):
    await skill_refinement_service.update_skill_refinement(request)


@skill_refinement_router.post("/skill/refine")
async def refine_skill_endpoint(
    request: RefineSkillRequest,
    skill_refinement_service: SkillRefinementService = Depends(get_skill_refinement_service),
):
    """Mode-gated skill refinement (locked/suggest/auto/auto_silent). The agent
    reaches this via the ``refine_skill`` MCP tool; the chat-loop net calls the
    same policy fn directly. Acts as the calling user (worker token)."""

    return await skill_refinement_service.refine_skill(request)
