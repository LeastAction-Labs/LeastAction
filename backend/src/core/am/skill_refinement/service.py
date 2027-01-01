import uuid

from bson.objectid import ObjectId
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.user_context import get_user_laui
from src.common.exceptions import InvalidArgumentError, NotFoundError
from src.common.logger.logger import log_info
from src.core.am.skill_refinement.api_request import (
    RefineSkillRequest,
    UpdateSkillRefinementRequest,
)
from src.core.am.skill_refinement.repo import SkillRefinementRepository
from src.core.am.skill_refinement.schema import (
    SkillRefinement,
    SkillRefinementFilter,
    UpdateSkillRefinement,
)
from src.core.catalog.api_request import (
    BaseCreateItemRequest,
    CreateLinkRequest,
    SearchItemsFilter,
    SearchRequest,
)
from src.core.catalog.item.schema import CreateItem
from src.core.catalog.orchestrator import ItemOrchestrator

_APPLY_MODES = ("auto", "auto_silent")
_REFINEMENTS_FOLDER = "skill_refinement"  # a subfolder co-located with the skill


class SkillRefinementService:
    """Skill-refinement policy — the mode-gated apply (``agent_design.md`` §3.6 / §6).

    The single place that turns a proposed skill change (``section_from`` ->
    ``section_to``) into the right outcome, decided by the skill's ``learning_mode``:

        locked       -> refuse (no change)
        suggest      -> create a *pending* skill_refinement (human approves in the UI)
        auto         -> apply to the skill now + keep an *applied* skill_refinement record
        auto_silent  -> apply to the skill now, no record

    Used by both the ``refine_skill`` MCP tool (agent-driven, in-context) and the
    end-of-turn evaluator net in the chat loop (the deterministic catch). Idempotent:
    if the same change is already pending/applied on the skill it is a no-op, so the
    agent and the net can both call it safely.
    """

    def __init__(
        self, item_orchestrator: ItemOrchestrator, skill_refinement_repo: SkillRefinementRepository
    ) -> None:
        self.item_orchestrator = item_orchestrator
        self.skill_refinement_repo = skill_refinement_repo

    async def refine_skill(self, request: RefineSkillRequest) -> dict:
        """Propose/apply a change to ``skill_laui`` per its ``learning_mode``.

        Returns ``{status, mode, applied, skill_laui, refinement_laui}`` where
        ``status`` is one of ``locked`` / ``proposed`` / ``applied`` / ``duplicate``
        / ``noop`` / ``error``.
        """

        skill_laui = request.skill_laui
        skill = await self.item_orchestrator.catalog_service.find_item(skill_laui)
        if skill.item_type != "skill":
            raise InvalidArgumentError("the skill_laui item should be of item_type skill")

        mode = mode = (getattr(skill, "learning_mode", None) or "suggest").strip()
        block = (request.section_to or "").strip()
        summary = block.lstrip("-•* ").strip() or (request.reason or "").strip()
        if not summary:
            return {
                "status": "noop",
                "applied": False,
                "skill_laui": skill_laui,
                "detail": "nothing to add",
            }
        if not block:
            block = "- " + summary

        if mode == "locked":
            return {
                "status": "locked",
                "mode": mode,
                "applied": False,
                "skill_laui": skill_laui,
                "detail": "skill is locked; not updated",
            }

        project_laui = skill.project_laui
        account_laui = skill.account_laui
        skill_folder = skill.parent_laui  # the folder the skill lives in

        creates_record = mode != "auto_silent"  # suggest -> pending, auto -> applied record
        rf_folder = None
        if creates_record:
            rf_folder_item = CreateItem(
                item_type="folder.ai",
                name=_REFINEMENTS_FOLDER,
                parent_laui=skill_folder,
                account_laui=account_laui,
                project_laui=project_laui,
            )
            rf_folder = await self.item_orchestrator.ensure_item_exists(
                BaseCreateItemRequest(**rf_folder_item.model_dump())
            )

            # idempotency: a matching change already recorded for THIS skill is a no-op
            # (covers the agent calling refine_skill in-turn AND the end-of-turn net).

            try:
                skill_refinement_item = await self.item_orchestrator.search_item(
                    SearchRequest(
                        item_filter=SearchItemsFilter(
                            parent_laui=rf_folder,
                            item_type="skill_refinement",
                            **{"target_skill_laui": skill_laui, "section_to": block},
                        )
                    )
                )
                if (state := getattr(skill_refinement_item, "state", None)) in [
                    "pending",
                    "applied",
                ]:
                    return {
                        "status": "duplicate",
                        "mode": mode,
                        "applied": state == "applied",
                        "skill_laui": skill_laui,
                        "refinement_laui": skill_refinement_item.laui,
                    }
            except NotFoundError:
                pass

        applied = mode in _APPLY_MODES
        if applied:
            new_content = self._apply_to_content(
                getattr(skill, "content", ""), request.section_from, block, block
            )
            await self.item_orchestrator.create_item(
                BaseCreateItemRequest(
                    **{
                        "item_type": "skill",
                        "name": skill.name,
                        "parent_laui": skill_folder,
                        "project_laui": project_laui,
                        "account_laui": account_laui,
                        "learning_mode": mode,
                        "content": new_content,
                    }
                )
            )

        refinement_laui = None
        if creates_record:
            state = "pending" if mode == "suggest" else "applied"
            ref = await self.item_orchestrator.create_item(
                BaseCreateItemRequest(
                    **{
                        "item_type": "skill_refinement",
                        "name": (summary[:72] + " · " + uuid.uuid4().hex[:4]),
                        # live in the skill_refinements folder (folder-parent rule); associate to
                        # the skill via target_skill_laui + a soft-link so the SkillsPanel /
                        # get_children(skill) review queue shows it.
                        "parent_laui": rf_folder,
                        "project_laui": project_laui,
                        "account_laui": account_laui,
                        "target_skill_laui": skill_laui,
                        "section_from": request.section_from,
                        "section_to": block,
                        "diff_summary": summary,
                        "rationale": request.reason,
                        "state": state,
                        "source_session_id": request.source_session_id,
                        "source_agent_task_laui": request.source_agent_task_laui,
                    }
                )
            )
            refinement_laui = ref.item_laui
            await self.item_orchestrator.create_link(
                CreateLinkRequest(parent_laui=skill_laui, child_laui=ObjectId(refinement_laui))
            )

        log_info(
            "am",
            "am.skill.refine",
            "refine_skill",
            f"skill={skill_laui} mode={mode} applied={applied} ref={refinement_laui}",
        )
        # an explicit message so the agent relays the true status to the user — a
        # `suggest` change is only PROPOSED (not yet active), not "now in effect".
        message = (
            "Applied to the skill (took effect immediately)."
            if applied
            else "Proposed as a pending refinement — it is NOT active yet and needs human "
            "approval in the Skills panel before it changes behaviour."
        )
        return {
            "status": "applied" if applied else "proposed",
            "mode": mode,
            "applied": applied,
            "skill_laui": str(skill_laui),
            "refinement_laui": refinement_laui,
            "message": message,
        }

    def _apply_to_content(
        self, content: str, section_from: str, section_to: str, block: str
    ) -> str:
        """Replace ``section_from`` with ``section_to`` if it is present; otherwise
        append ``block`` as a new line."""
        if section_from and section_from.strip() and section_from in content:
            return content.replace(section_from, section_to).strip()
        if content.strip():
            return (content.rstrip() + "\n" + block).strip()
        return block.strip()

    async def update_skill_refinement(self, request: UpdateSkillRefinementRequest):
        await self.skill_refinement_repo.update_skill_refinement(
            UpdateSkillRefinement(
                laui=request.skill_refinement_laui,
                state=request.state,
                reviewed_by=ObjectId(get_user_laui()),
            )
        )

    async def get_skill_refinements(self, skill_laui: PydanticObjectId):
        return await self.skill_refinement_repo.find_skill_refinements(
            filter=SkillRefinementFilter(target_skill_laui=skill_laui), limit=100
        )


from fastapi import Request


def get_skill_refinement_service(request: Request) -> SkillRefinementService:
    return request.app.state.skill_refinement_service
