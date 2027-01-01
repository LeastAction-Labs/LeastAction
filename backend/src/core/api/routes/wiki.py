from typing import Annotated

from aioredlock.utility import re
from fastapi import APIRouter, File, Response, UploadFile
from fastapi.param_functions import Depends
from pydantic import BaseModel
from pydantic_mongo import PydanticObjectId
from starlette.exceptions import HTTPException

from src.common.context_vars.thread_context import get_thread_laui
from src.core.am.service import AgentManager, get_agent_manager
from src.core.am.thread.schema import ThreadState
from src.core.am.wiki.api_request import (
    ExportDocRequest,
    TagAction,
    WikiCRRequest,
    WikiCreateRequest,
    WikiIngestDocumentsRequest,
    WikiIngestFilesRequest,
    WikiSearchRequest,
    WikiStepApproveRequest,
    WikiTagRequest,
    WikiUpdateRequest,
)
from src.core.am.wiki.service import WikiService, get_wiki_service

wiki_router = APIRouter()


@wiki_router.post("/wiki/search")
async def wiki_search_endpoint(
    body: WikiSearchRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    """Semantic search over a doc_wiki's Qdrant collection (the VectorSync bridge).
    Acts as the calling user (worker token)."""
    return await wiki_service.search_wikis(body)


@wiki_router.post("/wiki/ingest")
async def wiki_ingest_endpoint(
    request: WikiIngestDocumentsRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    """Taskless VectorSync: embed uploaded documents into a Qdrant collection and
    create a knowledge doc_wiki for them. Acts as the calling user."""
    return await wiki_service.ingest_documents(request)


# access present
@wiki_router.post("/wiki/ingest_files")
async def wiki_ingest_files_endpoint(
    request: Annotated[WikiIngestFilesRequest, Depends(WikiIngestFilesRequest.as_form)],
    files: list[UploadFile] = File(default=[]),
    wiki_service: WikiService = Depends(get_wiki_service),
):
    """Upload .docx/.pdf/.md/.txt files, extract their text server-side, then ingest
    them (full = vectorize, metadata = description only). Acts as the calling user.

    ``target_laui`` vectorises ONTO an existing doc_wiki instead of creating a new
    one — for a file already uploaded to the team's Drive as a catalog row, which
    is how an attached source of truth arrives. Without it that file exists in
    Mongo and in Drive but has no vectors, so ``search_wiki`` over it returns
    "wiki is missing collection_name or connection" and the agent cannot read the
    source it was just given."""

    request.files = files
    return await wiki_service.ingest_files(request)


# access not needed ,  more like data transforming endpoint
@wiki_router.post("/export/doc")
async def export_doc_endpoint(
    request: ExportDocRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    """Render agent-drafted Markdown to a downloadable DOCX or PDF file."""
    data, media_type = wiki_service.render(request)
    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", request.filename or "document").strip() or "document"
    ext = request.format.lower()
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe}.{ext}"'},
    )


@wiki_router.post("/wiki/update")
async def wiki_update_endpoint(
    request: WikiUpdateRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    """Scroll-feed writeback: stamp the source card's status/thread and/or append a
    deliverable version (soft-linked to the source). Acts as the calling user."""
    return await wiki_service.update_wiki(request)


@wiki_router.post("/wiki/cr")
async def wiki_cr_endpoint(
    request: WikiCRRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    """File a change-request on a card's deliverable (a highlighted span + an ask).

    The CR is *queued* (status ``open``) — it does NOT spawn its own thread. The
    reviewer batches the open CRs back into the document's original thread (which
    already holds all the drafting context) via "Act on requests"; that one run
    produces a new version and resolves the CRs (``update_wiki(cr_lauis=[…])``).
    Returns {cr_laui}."""
    return await wiki_service.create_cr(request)


# acecss protected
@wiki_router.post("/wiki/tag")
async def wiki_handle_tag_endpoint(
    request: WikiTagRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    if request.action == TagAction.ADD:
        return await wiki_service.add_tag(request)
    return await wiki_service.remove_tag(request)


@wiki_router.post("/wiki/request")
async def wiki_create_request_endpoint(
    request: WikiCreateRequest, wiki_service: WikiService = Depends(get_wiki_service)
):
    """Ingestion primitive: create a request card in a team's Inbox from an external
    source (connector sync / email). Idempotent on (source, source_ref). Returns
    {status, wiki_laui, created}."""
    try:
        return await wiki_service.create_request(request)
    except Exception as e:
        raise e


# access protected (run_agent_task checks edit access on the executing agent)
@wiki_router.post("/wiki/{wiki_laui}/steps/{step_id}/approve")
async def wiki_step_approve_endpoint(
    wiki_laui: PydanticObjectId,
    step_id: str,
    body: WikiStepApproveRequest | None = None,
    agent_manager: AgentManager = Depends(get_agent_manager),
):
    """Human approval of a plan step (or all remaining) → the agent executes it, in
    ``thread_laui`` when given (chat plan mode), else in a NEW thread.

    Human-only: refused from inside an agent run, and deliberately not an MCP tool
    (an agent must not approve its own plan). Gated in order — see
    ``manage.approve_step``. Returns {steps, thread_laui}."""
    body = body or WikiStepApproveRequest()
    if get_thread_laui():
        raise HTTPException(status_code=403, detail="steps are approved by a person, not an agent")

    return await agent_manager.wiki_step_approve_endpoint(body, wiki_laui, step_id)
