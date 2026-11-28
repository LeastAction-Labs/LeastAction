from datetime import UTC, datetime
from bson.objectid import ObjectId
from pydantic_mongo.fields import PydanticObjectId

from src.core.am.api_request import UpdateThreadRequest
from src.core.am.config import COLL_CHECKPOINTS, AMConfig
from src.core.am.schema import Turn
from src.core.am.thread.repo import ThreadRepository
from src.core.am.thread.schema import (
    CreateThread, Thread, ThreadEnhanced, ThreadFilter,
    ThreadProjection, ThreadState, UpdateThread,
)
from src.core.am.transcript.repo import TranscriptRepository
from src.core.am.transcript.schema import CreateTranscript, Role, TranscriptProjection
from src.core.db.transaction import transactional


class ThreadService:
    def __init__(self, thread_repo: ThreadRepository, transcript_repo: TranscriptRepository) -> None:
        self.thread_repo = thread_repo
        self.transcript_repo = transcript_repo
        self.am_config = AMConfig()

    async def create_thread(self, thread: CreateThread) -> PydanticObjectId:
        return await self.thread_repo.create_thread(thread)

    async def get_thread(self, thread_laui: PydanticObjectId) -> Thread:
        return await self.thread_repo.get_thread(thread_laui)

    async def get_thread_enhanced(self, thread_laui: PydanticObjectId) -> ThreadEnhanced:
        thread: Thread = await self._reconcile_stale_thread(thread_laui)
        turns = await self.get_turns(thread_laui)
        return ThreadEnhanced(
            **thread.model_dump(),
            turns=turns
        )

    @transactional
    async def _reconcile_stale_thread(self, thread_laui: PydanticObjectId) -> Thread:
        thread = await self.get_thread(thread_laui)
        state = thread.state
        if state not in (ThreadState.RUNNING, ThreadState.SCHEDULED):
            return thread
        stale_after = int(self.am_config.stale_running_after_seconds)
        if state == ThreadState.SCHEDULED:
            stale_after = max(stale_after * 5, 900)
        last_seen = thread.last_heartbeat or thread.updated_at or thread.created_at
        if (datetime.now(UTC) - last_seen.astimezone(UTC)).total_seconds() <= stale_after:
            return thread
        return await self.append_turn(
            Turn(
                role=Role.SYSTEM,
                content="The worker running this thread stopped responding - run abandoned; partial work saved.",
            ),
            UpdateThread(
                laui=ObjectId(thread.laui),
                state=ThreadState.ERROR
            ),
            return_thread=True
        )

    async def get_threads(
        self, filter: ThreadFilter, limit: int = 50
    ) -> list[ThreadProjection]:
        """All threads tagged to a doc_wiki card (across agents), newest first —
        the Chat sub-tabs. Each carries agent_task_laui + a title."""
        threads = await self.thread_repo.find_threads(
            filter,
            projections=["agent_task_laui", "state", "title", "created_at", "updated_at"],
            sort_by="updated_at",
            sort_order="desc",
            limit=limit
        )
        """
        for t in threads:
            if not getattr(t, "title", None):
                try:
                    transcript = await self.transcript_repo.find_transcript(
                        {"thread_laui": ObjectId(t.laui), "role": "user"},
                        ["content"],
                        sort_by="turn_index"
                    )
                    content = getattr(transcript, "content", "")
                    t.title = content[:60] + ("…" if len(content) > 60 else "")
                except NotFoundError:
                    t.title = ""
                    pass
        """
        return threads

    async def update_thread(self, thread: UpdateThread) -> PydanticObjectId:
        return await self.thread_repo.update_thread(thread)

    async def handle_update_thread_request(self, request: UpdateThreadRequest):
        thread_update = UpdateThread(laui=request.thread_laui, **request.model_dump(exclude_unset=True))
        if request.cancel_requested:
            thread = await self.get_thread(request.thread_laui)
            if thread.state == ThreadState.AWAITING_HANDOVER or thread.pending_approvals:
                thread_update.pending_approvals = []
                thread_update.state = ThreadState.CANCELLED
        if request.return_thread:
            return await self.thread_repo.update_thread(thread_update, True)
        return await self.update_thread(thread_update)

    @transactional
    async def append_turn(self, turn: Turn, new_thread: UpdateThread, return_thread: bool = False) -> int | Thread:

        # the repo update increments turn_index by passed value
        new_thread.turn_index = 1

        thread = await self.thread_repo.update_thread(new_thread, return_document=True)

        await self.transcript_repo.create_transcript(
            CreateTranscript(
                **turn.model_dump(),
                thread_laui=ObjectId(thread.laui),
                turn_index=thread.turn_index
            )
        )

        if return_thread:
            return thread

        return thread.turn_index

    async def get_turns(self, thread_laui: PydanticObjectId, limit: int = 5000) -> list[TranscriptProjection]:
        # Sorted ascending and capped, so the cap keeps the OLDEST N turns.
        # 5000 is well clear of any real run; paginate if that ever changes.
        return await self.transcript_repo.find_transcripts({"thread_laui": thread_laui}, sort_by="turn_index", limit=limit)

    @transactional
    async def delete_thread(self, thread_laui: PydanticObjectId):
        """Permanently delete an owned thread + its transcript and checkpoints
        (both the legacy ``CheckpointRepository`` window and, if this thread
        ever ran on the deep engine, its LangGraph checkpoint/writes docs —
        both are keyed by ``thread_laui`` so a blind delete is safe even when a
        thread never touched one of the two)."""
        await self.thread_repo.delete_thread(thread_laui)
        await self.transcript_repo.delete_transcripts({"thread_laui": thread_laui})
        await self.thread_repo.db[COLL_CHECKPOINTS].delete_many({"thread_laui": thread_laui})
        await self.thread_repo.db[self.am_config.lg_checkpoint_collection].delete_many(
            {"thread_laui": thread_laui}
        )
        await self.thread_repo.db[self.am_config.lg_checkpoint_writes_collection].delete_many(
            {"thread_laui": thread_laui}
        )


from fastapi import Request


def get_thread_service(request: Request) -> ThreadService:
    return request.app.state.thread_service
