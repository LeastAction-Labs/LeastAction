from datetime import datetime, UTC
from typing import Any, Literal, overload
from bson import ObjectId
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.user_context import get_user_laui
from src.core.am.thread.schema import Thread, ThreadFilter, UpdateThread, ThreadProjection
from src.common.exceptions import NotFoundError
from src.common.logger.logger import log_error
from src.core.am.thread.schema import CreateThread
from src.core.db.transaction import session_context
from src.core.db.types import MongoDatabase
from src.core.encrypt.service import EncryptionService


class ThreadRepository:
    def __init__(self, db: MongoDatabase, encryption_service: EncryptionService):
        self.db = db
        self.collection_name = "am_threads"
        self.account_laui = None
        self.encryption_service = encryption_service

    async def create_thread(self, thread: CreateThread) -> PydanticObjectId:
        try:
            session = session_context.get()
            thread.calling_user_laui = ObjectId(get_user_laui())
            db_thread = await self.db[self.collection_name].insert_one(thread.model_dump(), session=session)
            return db_thread.inserted_id
        except Exception as e:
            log_error("API", "thread_repository", "create_thread", str(e))
            raise

    @overload
    async def get_thread(
        self,
        thread_laui: PydanticObjectId,
        projections: Literal[None] = None
    ) -> Thread:
        pass

    @overload
    async def get_thread(
        self,
        thread_laui: PydanticObjectId,
        projections: list[str]
    ) -> ThreadProjection:
        pass

    async def get_thread(
        self,
        thread_laui: PydanticObjectId,
        projections: list[str] | None = None
    ) -> Thread | ThreadProjection:
        try:
            if not projections:
                projections = []
            session = session_context.get()
            thread = await self.db[self.collection_name].find_one({"_id": thread_laui}, projections, session=session)
            if not thread:
                raise NotFoundError(f"thread not found with thread_laui: {thread_laui}")
            return ThreadProjection(**thread) if projections else Thread(**thread)
        except Exception as e:
            log_error("API", "thread_repository", "get_thread", str(e))
            raise

    @overload
    async def update_thread(
        self,
        thread: UpdateThread,
        return_document: Literal[False] = False,
    ) -> PydanticObjectId: ...

    @overload
    async def update_thread(
        self,
        thread: UpdateThread,
        return_document: Literal[True],
    ) -> Thread: ...

    async def update_thread(self, thread: UpdateThread, return_document: bool = False) -> PydanticObjectId | Thread:
        try:
            session = session_context.get()

            update_dict: dict[str, Any] = {"$set": {"updated_at": datetime.now(UTC)}}
            for key, value in thread.model_dump(exclude={"laui"}, exclude_none=True).items():
                if key == "source_wiki_lauis":
                    update_dict["$addToSet"] = {key: {"$each": value}}
                    continue
                if key in ["limit_extra_runs", "limit_extra_tool_calls", "turn_index", "total_cost_usd"]:
                    update_dict.setdefault("$inc", {})[key] = value
                    continue
                update_dict["$set"][key] = value

            if return_document:
                db_result = await self.db[self.collection_name].find_one_and_update(
                    {"_id": thread.laui},
                    update_dict,
                    return_document=True,
                    session=session
                )
                if not db_result:
                    raise NotFoundError(f"Thread not found with laui: {thread.laui}")
                return Thread(**db_result)

            db_result = await self.db[self.collection_name].update_one(
                {"_id": thread.laui},
                update_dict,
                session=session
            )

            if db_result.matched_count == 0:
                raise NotFoundError(f"Thread not found with laui: {thread.laui}")
            return thread.laui

        except Exception as e:
            log_error("API", "thread_repository", "update_thread", str(e))
            raise

    async def find_threads(
        self,
        filter: ThreadFilter,
        projections: list[str] | None = None,
        offset: int = 0,
        limit: int = 100,
        sort_by: str = "updated_at",
        sort_order: str = "asc",
    ) -> list[ThreadProjection]:
        try:
            if not projections:
                projections = []
            session = session_context.get()
            sort_direction = 1 if sort_order != "desc" else -1
            sort_field = sort_by
            filter_dict: dict[str, Any] = {}
            for key, value in filter.model_dump(exclude_unset=True).items():
                if key == "source_wiki_laui":
                    filter_dict["$or"] = [
                        {"source_wiki_laui": value},
                        {"source_wiki_lauis": value}
                    ]
                    continue
                filter_dict[key] = value
            threads = (
                await self.db[self.collection_name]
                .find(filter_dict, projections, session=session)
                .sort(sort_field, sort_direction)
                .skip(offset)
                .limit(limit)
                .to_list(length=None)
            )
            return [ThreadProjection(**thread) for thread in threads]
        except Exception as e:
            log_error("API", "thread_repository", "find_threads", str(e))
            raise

    async def delete_thread(self, thread_laui: PydanticObjectId):
        try:
            session = session_context.get()
            delete_result = await self.db[self.collection_name].delete_one({"_id": thread_laui}, session=session)
            if not delete_result.deleted_count:
                raise NotFoundError(f"Thread not found with thread laui:{thread_laui}")
        except Exception as e:
            log_error("API", "thread_repository", "delete_thread", str(e))
            raise
