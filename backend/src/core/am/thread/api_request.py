from pydantic_mongo import PydanticObjectId

from src.core.am.schema import Turn


class TurnRequest(Turn):
    thread_laui: PydanticObjectId
    cost_usd: float | None = None
