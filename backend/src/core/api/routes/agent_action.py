from bson import ObjectId
from fastapi.param_functions import Depends
from fastapi.routing import APIRouter
from pydantic import BaseModel
from pydantic_mongo.fields import PydanticObjectId
import uuid

from src.core.am.celery.client import dispatch_agent_action
from src.common.context_vars.user_context import get_user_laui
from src.common.exceptions import ConflictError, InvalidArgumentError, NotFoundError
from src.common.logger.logger import log_info
from src.core.am.api_request import Decision, PushRequest
from src.core.am.service import AgentManager, get_agent_manager
from src.core.api.utils import convert_objectid_to_str
from src.core.catalog.api_request import BaseCreateItemRequest
from src.core.catalog.orchestrator import ItemOrchestrator, get_item_orchestrator
from src.core.ee.keto.access_reader import AccessReader, get_access_reader
from src.core.task.celery_orchestrator import CeleryOrchestrator, get_celery_orchestrator


class AgentActionRequest(BaseModel):
    agent_action_laui: PydanticObjectId
    decision: Decision
    # With a reject: what the reviewer wants changed. It goes back to the agent, in the
    # conversation that queued the action, so the agent can queue a corrected one.
    message: str | None = None


def _change_request_prompt(item, message: str) -> str:
    wiki = getattr(item, "source_wiki_laui", None)
    return (
        f"A reviewer asked for a change to the action you queued for approval: "
        f'"{getattr(item, "summary", None) or getattr(item, "name", "")}" (agent_action {item.laui}). '
        "That action was declined and will not run.\n\n"
        f"Requested change: {message}\n\n"
        "Make this change, then queue the corrected action so it can be reviewed again."
        + (f" Keep doc_wiki {wiki} in step with it (update_wiki)." if wiki else "")
    )


agent_action_router = APIRouter()


@agent_action_router.post("/agent_action")
async def approve_agent_action(
    request: AgentActionRequest,
    item_orchestrator: ItemOrchestrator = Depends(get_item_orchestrator),
    celery_orchestrator: CeleryOrchestrator = Depends(get_celery_orchestrator),
    access_reader: AccessReader = Depends(get_access_reader),
    agent_manager: AgentManager = Depends(get_agent_manager),
):
    """Approve a queued external action (manual_confirmation agent): flip it to
    ``executing`` and dispatch a worker that replays the exact captured tool
    call as the user, then records done/failed on the same item.

    A reject with a ``message`` is a change request: the action never runs, and the
    message goes to the thread that queued it."""

    message = (request.message or "").strip()
    if message and request.decision != Decision.REJECT:
        raise InvalidArgumentError("a message can only be sent with a reject decision")

    await access_reader.check_item_edit_access(str(request.agent_action_laui), get_user_laui())

    item = await item_orchestrator.catalog_service.find_item(item_laui=request.agent_action_laui)
    if not item or item.item_type != "agent_action":
        raise NotFoundError("agent_action not found")
    if getattr(item, "status", "") != "pending_approval":
        raise ConflictError("action is not awaiting approval")
    if message and not getattr(item, "thread_laui", None):
        raise ConflictError("this action has no conversation to send the change request to")

    item.status = "executing" if request.decision == Decision.APPROVE else "rejected"
    await item_orchestrator.create_item(request=BaseCreateItemRequest(**item.model_dump()))

    if message:
        try:
            await agent_manager.push_to_thread(
                PushRequest(
                    thread_laui=ObjectId(str(item.thread_laui)),
                    prompt=_change_request_prompt(item, message),
                )
            )
        except Exception:
            # The agent never got the request: leave the action reviewable.
            item.status = "pending_approval"
            await item_orchestrator.create_item(request=BaseCreateItemRequest(**item.model_dump()))
            raise

    if request.decision == Decision.APPROVE:
        token = await celery_orchestrator.generate_access_token(user_laui=get_user_laui())
        task_id = dispatch_agent_action(
            convert_objectid_to_str({
                "item_laui": request.agent_action_laui,
                "user_laui": get_user_laui(),
                "user_access_token": token,
                "session_id": uuid.uuid4().hex,
            })
        )
        log_info("am", "agent_task_router", "agent_action", f"action={request.agent_action_laui} task={task_id}")
    return {"action_laui": str(request.agent_action_laui), "status": getattr(item, "status", "")}
