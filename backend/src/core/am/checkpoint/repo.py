import time
from src.core.db.types import MongoDatabase


class CheckpointRepository:
    def __init__(self, db: MongoDatabase):
        self.db = db
        self.collection_name = "am_checkpoints"
        self._window = 100
        # self._window = am_config.checkpoint_window_turns

    async def create_checkpoint(self, thread_laui: str, turn_index: int, state: dict) -> None:
        """Commit turn state. Idempotent on ``(thread_laui, turn_index)`` so a
        replayed turn after a crash overwrites rather than duplicates."""
        doc = {
            "thread_laui": thread_laui,
            "turn_index": turn_index,
            "state": state,
            "committed_at": time.time(),
        }
        await self.db[self.collection_name].update_one(
            {"thread_laui": thread_laui, "turn_index": turn_index},
            {"$set": doc},
            upsert=True,
        )
        await self._prune(thread_laui, turn_index)

    async def load_latest(self, thread_laui: str) -> dict | None:
        doc = await self.db[self.collection_name].find_one(
            {"thread_laui": thread_laui}, sort=[("turn_index", -1)]
        )
        return doc.get("state") if doc else None

    async def _prune(self, thread_laui: str, latest_turn: int) -> None:
        """Keep only the last ``checkpoint_window_turns`` checkpoints inline;
        older turns remain in the transcript collection for replay/audit."""
        cutoff = latest_turn - self._window
        if cutoff > 0:
            await self.db[self.collection_name].delete_many(
                {"thread_laui": thread_laui, "turn_index": {"$lte": cutoff}}
            )
