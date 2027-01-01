from enum import Enum

from fastapi import Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from pydantic_mongo.fields import PydanticObjectId

from src.core.am.thread.schema import ThreadState


class WikiSearchRequest(BaseModel):
    query: str
    top_k: int = 5
    wiki_lauis: list[PydanticObjectId] | None = None
    wiki_laui: PydanticObjectId | None = None


class IngestMode(str, Enum):
    FULL = "full"
    METADATA = "metadata"


class WikiIngestDocumentsRequest(BaseModel):
    name: str
    documents: list[dict]  # [{key, text}]
    collection_name: str | None = None
    team_laui: PydanticObjectId
    recreate: bool = False  # drop+rebuild the collection (scheduled Drive re-sync)
    mode: IngestMode = IngestMode.FULL  # "full" (vectorize) | "metadata" (description only)
    tags: list[str] | None = None  # user-supplied tags stamped + soft-linked on the card
    source: str | None = None  # "upload" | "gdrive" | "onedrive" | ...
    source_id: str | None = None  # the provider's own file id


class WikiIngestFilesRequest(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    name: str
    pasted: str = ""
    team_laui: str = ""
    mode: str = "full"
    tags: str = ""
    source: str = ""
    source_id: str = ""
    files: list[UploadFile] = Field(default_factory=list)

    @classmethod
    def as_form(
        cls,
        name: str = Form(...),
        pasted: str = Form(default=""),
        team_laui: str = Form(default=""),
        mode: str = Form(default="full"),
        tags: str = Form(default=""),
        source: str = Form(default=""),
        source_id: str = Form(default=""),
    ):
        return cls(
            name=name,
            pasted=pasted,
            team_laui=team_laui,
            mode=mode,
            tags=tags,
            source=source,
            source_id=source_id,
        )


class FileFormat(str, Enum):
    PDF = "pdf"
    DOCX = "docx"


class ExportDocRequest(BaseModel):
    markdown: str
    filename: str = "document"
    format: FileFormat = FileFormat.PDF
    title: str | None = None


class WikiCRRequest(BaseModel):
    wiki_laui: PydanticObjectId
    anchor: str
    instruction: str
    target_revision: int | None = None
    agent_laui: PydanticObjectId | None = None


class WikiUpdateRequest(BaseModel):
    status: str | None = None
    wiki_laui: PydanticObjectId
    thread_laui: PydanticObjectId | None = None
    assigned_agent_laui: PydanticObjectId | None = None
    child_name: str | None = None
    child_summary: str | None = None
    child_content: str | None = None
    child_kind: str = "deliverable"
    child_tag: str | None = None
    child_status: str | None = None
    cr_laui: PydanticObjectId | None = None  # a single change-request this revision resolves
    cr_lauis: list[PydanticObjectId] | None = None  # batch: change-requests this revision resolves
    steps: list[str | dict] | None = (
        None  # declare the doc's gated steps (titles or {title, agent_laui})
    )
    step: str | None = None  # an agent run reporting the step it executed …
    step_status: str | None = None  # … done | failed
    step_result: str | None = None


class TagAction(str, Enum):
    ADD = "add"
    REMOVE = "remove"


class WikiTagRequest(BaseModel):
    tag: str
    team_laui: PydanticObjectId
    wiki_laui: PydanticObjectId
    action: TagAction = TagAction.ADD


class WikiCreateRequest(BaseModel):
    team_laui: PydanticObjectId
    source: str
    source_ref: str
    name: str
    summary: str | None = None
    tags: list[str] | None = None
    status: str = "new"
    source_url: str | None = None
    # optional structured email fields (for connectors like Gmail) — additive,
    # used only for the rich detail view.
    body: str | None = None
    email_subject: str | None = None
    email_from: str | None = None
    email_to: str | None = None
    email_cc: str | None = None
    email_date: str | None = None
    assignee: str | None = None
    inherit: bool = True
    access_patch: dict | None = None


class WikiStepApproveRequest(BaseModel):
    thread_laui: str | None = (
        None  # run in this conversation (plan mode in chat); else a new thread
    )
    all: bool = False  # approve this step and every remaining one (run in order)
