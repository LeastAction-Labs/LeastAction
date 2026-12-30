from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.user_context import get_user_laui
from src.core.am.api_request import GetThreadsRequest, PushRequest, UpdateThreadRequest
from src.core.am.schema import Turn
from src.core.am.service import AgentManager, ThreadService, get_agent_manager
from src.core.am.thread.api_request import TurnRequest
from src.core.am.thread.service import ThreadService, get_thread_service
from src.core.am.thread.schema import Thread, ThreadFilter, UpdateThread
from src.core.am.thread.service import ThreadService, get_thread_service
from src.core.api.utils import convert_objectid_to_str
from src.core.ee.keto.access_reader import AccessReader, get_access_reader

thread_router = APIRouter()


@thread_router.get("/threads")
async def list_threads(
    request: Annotated[GetThreadsRequest, Query()],
    tm: ThreadService = Depends(get_thread_service),
    access_reader: AccessReader = Depends(get_access_reader),
):
    """Recent threads. By agent_task: the calling user's own (history picker). By
    wiki_laui: every conversation on that card, whoever started it, for anyone who can
    view the card (a reviewer is usually not the person whose run produced it)."""
    if request.wiki_laui:
        await access_reader.check_item_view_access(str(request.wiki_laui), get_user_laui())
        thread_filter = ThreadFilter(source_wiki_laui=request.wiki_laui)
        if request.agent_task_laui:
            thread_filter.agent_task_laui = request.agent_task_laui
    else:
        thread_filter = ThreadFilter(
            **request.model_dump(exclude_none=True), calling_user_laui=ObjectId(get_user_laui())
        )
    threads = await tm.get_threads(filter=thread_filter)
    threads = convert_objectid_to_str([t.model_dump() for t in threads])
    return {"threads": threads}


@thread_router.post("/thread/update")
async def update_thread(
    request: UpdateThreadRequest,
    thread_service: ThreadService = Depends(get_thread_service)
):
    response = await thread_service.handle_update_thread_request(request)
    if isinstance(response, Thread):
        return convert_objectid_to_str(response.model_dump())
    return str(response)


@thread_router.delete("/thread/{thread_laui}")
async def delete_thread(
    thread_laui: PydanticObjectId,
    tm: ThreadService = Depends(get_thread_service),
):
    """Permanently delete an owned thread (transcript + checkpoints included)."""
    deleted = await tm.delete_thread(thread_laui)
    return {"thread_laui": str(thread_laui), "deleted": deleted}


@thread_router.get("/thread/{thread_laui}")
async def get_thread(
    thread_laui: PydanticObjectId,
    enhanced: Annotated[bool, Query()] = False,
    thread_service: ThreadService = Depends(get_thread_service),
):
    if enhanced:
        return convert_objectid_to_str((await thread_service.get_thread_enhanced(thread_laui)).model_dump())
    return convert_objectid_to_str((await thread_service.get_thread(thread_laui)).model_dump())


@thread_router.post("/thread/push")
async def push_to_thread(
    request: PushRequest,
    agent_manager: AgentManager = Depends(get_agent_manager)
):
    """Mid-run chat push: deliver a prompt to a thread (Redis transport).

    Queuing alone is only enough while a worker is actually on the thread. If
    nothing is running, the prompt would sit in Redis forever — so start a turn
    for it (the engine drains queued pushes at the top of ``run``). That also
    closes the race the client cannot avoid: it chooses push-vs-run from a poll
    snapshot up to a second stale, so a run that finished in the meantime would
    otherwise swallow the message silently.
    """
    return convert_objectid_to_str((await agent_manager.push_to_thread(request)).model_dump())


@thread_router.post("/thread/turn")
async def add_turn(
    request: TurnRequest,
    thread_service: ThreadService = Depends(get_thread_service),
):
    update_thread = UpdateThread(
        laui=request.thread_laui,
    )
    if request.cost_usd:
        update_thread.total_cost_usd = request.cost_usd
    return await thread_service.append_turn(
        Turn(**request.model_dump()),
        update_thread
    )
