# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Skill refinements — the self-learning loop (``agent_design.md`` §3.6 / §6).

When a user gives a *standing* correction or rule ("from now on always X"), the
end-of-turn evaluator proposes a `skill_refinement`: a full proposed new skill
body, captured **pending** at ``lock_score = 0.0``. A human reviews it; on
**approve/merge** the refinement becomes the agent's *effective* skill content
(``lock_score = 1.0``) — so the agent's behaviour permanently changes.

Phase 0.5 keeps refinements in an AM ``am_skill_refinements`` collection and
applies an approved one as an override of the catalog skill's ``content`` (the
chat loop reads ``latest_merged`` at turn start). Promotion to catalog
``skill_refinement`` items + real skill versioning (§3.6) is the next step.
"""

from typing import Any
from datetime import UTC, datetime
from pydantic_mongo import PydanticObjectId

from src.common.exceptions import NotFoundError
from src.common.logger.logger import log_error
from src.core.am.skill_refinement.schema import (
    CreateSkillRefinement,
    RefinementState,
    SkillRefinement,
    SkillRefinementFilter,
    SkillRefinementProjection,
    UpdateSkillRefinement,
)
from src.core.db.transaction import session_context
from src.core.db.types import MongoDatabase


class SkillRefinementRepository:
    def __init__(self, db: MongoDatabase) -> None:
        self.db = db
        self.collection_name = "am_skill_refinements"

    async def create_skill_refinement(
        self, skill_refinement: CreateSkillRefinement
    ) -> PydanticObjectId:
        try:
            session = session_context.get()
            res = await self.db[self.collection_name].insert_one(
                skill_refinement.model_dump(), session=session
            )
            return res.inserted_id
        except Exception as e:
            log_error("API", "skill_refinement_repository", "create_skill_refinement", str(e))
            raise

    async def get_skill_refinement(
        self, skill_refinement_laui: PydanticObjectId
    ) -> SkillRefinement:
        try:
            session = session_context.get()
            skill_refinement = await self.db[self.collection_name].find_one(
                {"_id": skill_refinement_laui}, session=session
            )
            if not skill_refinement:
                raise NotFoundError(
                    f"skill_refinement not found with skill_refinement_laui: {skill_refinement_laui}"
                )
            return SkillRefinement(**skill_refinement)
        except Exception as e:
            log_error("API", "skill_refinement_repository", "get_skill_refinement", str(e))
            raise

    async def update_skill_refinement(
        self, skill_refinement: UpdateSkillRefinement
    ) -> PydanticObjectId:
        try:
            session = session_context.get()

            if skill_refinement.state == RefinementState.APPROVED:
                skill_refinement.lock_score = 0.8
            if skill_refinement.state == RefinementState.MERGED:
                skill_refinement.lock_score = 1.0

            update_dict: dict[str, Any] = {"$set": {"reviewed_at": datetime.now(UTC)}}
            for key, value in skill_refinement.model_dump(
                exclude={"laui"}, exclude_unset=True
            ).items():
                update_dict["$set"][key] = value

            db_result = await self.db[self.collection_name].update_one(
                {"_id": skill_refinement.laui}, update_dict, session=session
            )

            if db_result.matched_count == 0:
                raise NotFoundError(f"SkillRefinement not found with laui: {skill_refinement.laui}")
            return skill_refinement.laui

        except Exception as e:
            log_error("API", "skill_refinement_repository", "update_skill_refinement", str(e))
            raise

    async def find_skill_refinements(
        self,
        filter: SkillRefinementFilter,
        projections: list[str] | None = None,
        offset: int = 0,
        limit: int = 100,
        sort_by: str = "reviewed_at",
        sort_order: str = "asc",
    ) -> list[SkillRefinementProjection]:
        try:
            session = session_context.get()
            sort_direction = 1 if sort_order != "desc" else -1
            sort_field = sort_by
            filter_dict: dict[str, Any] = {}
            for key, value in filter.model_dump(exclude_unset=True).items():
                if key == "source_wiki_laui":
                    filter_dict["$or"] = [{"source_wiki_laui": value}, {"source_wiki_lauis": value}]
                    continue
                filter_dict[key] = value
            skill_refinements = (
                await self.db[self.collection_name]
                .find(filter_dict, projections or [], session=session)
                .sort(sort_field, sort_direction)
                .skip(offset)
                .limit(limit)
                .to_list(length=None)
            )
            return [
                SkillRefinementProjection(**skill_refinement)
                for skill_refinement in skill_refinements
            ]
        except Exception as e:
            log_error("API", "skill_refinement_repository", "find_skill_refinements", str(e))
            raise
