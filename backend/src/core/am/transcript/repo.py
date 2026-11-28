from typing import Any
from pydantic_mongo import PydanticObjectId

from src.common.exceptions import NotFoundError
from src.common.logger.logger import log_error
from src.core.am.transcript.schema import (
    CreateTranscript,
    Transcript,
    TranscriptProjection,
)
from src.core.db.transaction import session_context
from src.core.db.types import MongoDatabase


class TranscriptRepository:
    def __init__(self, db: MongoDatabase):
        self.db = db
        self.collection_name = "am_transcripts"

    async def create_transcript(
        self,
        transcript: CreateTranscript
    ) -> PydanticObjectId:
        try:
            session = session_context.get()

            result = await self.db[self.collection_name].insert_one(
                transcript.model_dump(),
                session=session
            )

            return result.inserted_id

        except Exception as e:
            log_error("API", "transcript_repository", "create_transcript", str(e))
            raise

    async def get_transcript(
        self,
        laui: PydanticObjectId
    ) -> Transcript:
        try:
            session = session_context.get()

            transcript = await self.db[self.collection_name].find_one(
                {"_id": laui},
                session=session
            )

            if not transcript:
                raise NotFoundError(f"Transcript not found with laui: {laui}")

            return Transcript(**transcript)

        except Exception as e:
            log_error("API", "transcript_repository", "get_transcript", str(e))
            raise

    async def find_transcripts(
        self,
        filter: dict[str, Any],
        projections: list[str] | None = None,
        offset: int = 0,
        limit: int = 100,
        sort_by: str = "updated_at",
        sort_order: str = "asc",
    ) -> list[TranscriptProjection]:
        try:
            session = session_context.get()
            projections = projections or []

            sort_direction = 1 if sort_order != "desc" else -1

            transcripts = (
                await self.db[self.collection_name]
                .find(filter, projections, session=session)
                .sort(sort_by, sort_direction)
                .skip(offset)
                .limit(limit)
                .to_list(length=None)
            )

            return [
                TranscriptProjection(**transcript)
                for transcript in transcripts
            ]

        except Exception as e:
            log_error("API", "transcript_repository", "find_transcripts", str(e))
            raise

    async def find_transcript(
        self,
        filter: dict[str, Any],
        projections: list[str] | None = None,
        sort_by: str = "updated_at",
        sort_order: str = "asc",
    ) -> TranscriptProjection:
        try:
            session = session_context.get()
            projections = projections or []

            sort_direction = 1 if sort_order != "desc" else -1

            transcript = await self.db[self.collection_name].find_one(
                filter,
                sort=[(sort_by, sort_direction)],
                projection=projections,
                session=session
            )

            if not transcript:
                raise NotFoundError(f"Transcript not found with filters: {filter}")

            return TranscriptProjection(**transcript)

        except Exception as e:
            log_error("API", "transcript_repository", "find_transcript", str(e))
            raise

    async def delete_transcripts(
        self,
        filter: dict[str, Any]
    ) -> None:
        try:
            if not filter:
                raise ValueError("delete_transcripts requires a non-empty filter")

            session = session_context.get()

            await self.db[self.collection_name].delete_many(
                filter,
                session=session
            )

        except Exception as e:
            log_error("API", "transcript_repository", "delete_transcripts", str(e))
            raise
