from typing import Any

from bson.objectid import ObjectId
from fastapi import HTTPException
from fastembed import TextEmbedding
from pydantic_mongo import PydanticObjectId
from qdrant_client import QdrantClient
import asyncio
import io
import os
from datetime import UTC, datetime
import re
import time
import uuid

from src.common.context_vars.thread_context import get_thread_laui
from src.common.exceptions import InvalidArgumentError, LAException, NotFoundError
from src.common.logger.logger import log_error, log_info
from src.core.am.wiki.api_request import (
    ExportDocRequest,
    FileFormat,
    IngestMode,
    WikiCRRequest,
    WikiCreateRequest,
    WikiIngestDocumentsRequest,
    WikiIngestFilesRequest,
    WikiSearchRequest,
    WikiTagRequest,
    WikiUpdateRequest,
)
from src.core.am.wiki.constants import HEADING, INLINE, PDF_CSS
from src.core.catalog.api_request import (
    BaseCreateItemRequest,
    CreateLinkRequest,
    DeleteItemRequest,
    GetItemsFilter,
    SearchItemsFilter,
    SearchItemsProjection,
    SearchRequest,
)
from src.core.catalog.item.schema import CreateItem
from src.core.catalog.orchestrator import ItemOrchestrator


class WikiService:
    def __init__(self, item_orchestrator: ItemOrchestrator) -> None:
        self.qdrant_client = QdrantClient(
            host="qdrant",
            port=6333,
        )
        self.embedding_model = TextEmbedding(model_name="sentence-transformers/all-MiniLM-L6-v2")
        self.item_orchestrator = item_orchestrator

    """doc.wiki query side — semantic search over the vectors a VectorSync filled.

    A ``doc.wiki`` catalog item is the bridge: it points at a Qdrant ``collection``
    (filled by an ``AWSS3ToLeastActionQdrant`` task) on a Qdrant ``connection``, with
    the ``embedding_model`` used. Query = embed the question with the same model
    (``fastembed`` — ONNX, no torch, so the API stays light; vectors are compatible
    with the operator's all-MiniLM-L6-v2 for cosine search) and search the collection.
    A *child* wiki additionally carries ``source_key`` to scope the search to one doc.
    """

    def _embed_many(self, texts: list[str]) -> list[list]:
        """Embed a batch. The one place the model is constructed — loading MiniLM is
        tens of seconds cold, so search and ingest share this cache rather than each
        keeping their own (and ``warm_embedder`` pays it once, at startup)."""

        return [v.tolist() for v in self.embedding_model.embed(texts)]

    def _embed(self, text: str) -> list[float]:
        """Embed one query into the flat vector shape expected by Qdrant."""
        vectors = list(self.embedding_model.embed([text]))
        return vectors[0].tolist()

    def _search_sync(self, collection, query, top_k, source_key=None) -> list[dict]:
        vector = self._embed(query)
        query_filter = None
        if source_key:
            from qdrant_client.http import models as qm

            query_filter = qm.Filter(
                must=[qm.FieldCondition(key="key", match=qm.MatchValue(value=source_key))]
            )
        hits = self.qdrant_client.search(
            collection_name=collection,
            query_vector=vector,
            limit=top_k,
            query_filter=query_filter,
            with_payload=True,
        )
        out = []
        for h in hits:
            hit: dict[str, Any] = {
                "score": round(float(h.score), 4),
            }
            payload = h.payload or {}
            if payload:
                hit.update(
                    {
                        "text": payload.get("text"),
                        "key": payload.get("key"),
                        "chunk_index": payload.get("chunk_index"),
                    }
                )
            for field in ("wiki_laui", "source", "source_id"):
                if value := payload.get(field):
                    hit[field] = value
            out.append(hit)
        return out

    async def search_wikis(self, request: WikiSearchRequest) -> dict:
        query, top_k = request.query, request.top_k
        if request.wiki_laui:
            return await self.search_wiki(request.wiki_laui, query, top_k)

        lauis = [w for w in (request.wiki_lauis or []) if w]
        if not lauis:
            return {"error": "no sources to search", "results": []}
        if len(lauis) == 1:
            return await self.search_wiki(lauis[0], query, top_k)

        results: list[dict] = []
        errors: list[dict] = []
        searched: list[str] = []
        for laui in lauis:
            try:
                one = await self.search_wiki(laui, query, top_k)
                searched.append(str(laui))
                for hit in one.get("results") or []:
                    results.append({**hit, "wiki_laui": laui})
            except LAException as e:
                errors.append({"wiki_laui": laui, "error": e.message})
            except Exception as e:
                errors.append({"wiki_laui": laui, "error": str(e)})

        results.sort(key=lambda h: h.get("score") or 0, reverse=True)
        out = {
            "wiki_lauis": searched,
            "query": query,
            "results": results[:top_k],
        }
        if errors:
            out["errors"] = errors
        return out

    async def search_wiki(self, wiki_laui: PydanticObjectId, query: str, top_k: int = 5) -> dict:
        """Embed ``query`` and return the top matching chunks from the wiki's Qdrant
        collection: ``{wiki_laui, collection, query, results: [{text, key, score}]}``."""
        wiki = await self.item_orchestrator.catalog_service.find_item(wiki_laui)
        if wiki.item_type != "doc_wiki":
            raise InvalidArgumentError("the wiki_laui item must be of type doc_wiki")
        collection = getattr(wiki, "collection_name", None)
        source_key = getattr(
            wiki, "source_key", None
        )  # set on a per-doc child -> scope to that doc
        if not collection:
            return {"error": "wiki has no Qdrant collection configured", "results": []}
        try:
            results = await asyncio.to_thread(
                self._search_sync, collection, query, top_k, source_key
            )
        except Exception as e:
            log_error("am", "am.wiki", "search", f"{wiki_laui}: {e}")
            return {"error": str(e), "results": []}
        return {
            "wiki_laui": str(wiki_laui),
            "collection": collection,
            "query": query,
            "results": results,
        }

    def extract_text(self, filename: str, data: bytes) -> str:
        """Extract UTF-8 text from ``data`` based on ``filename``'s extension.
        Raises ``ValueError`` for an unsupported extension."""

        def _from_docx(data: bytes) -> str:
            from docx import Document

            doc = Document(io.BytesIO(data))
            parts: list[str] = []
            for p in doc.paragraphs:
                if p.text.strip():
                    parts.append(p.text)
            # include simple tables (row cells joined by tabs)
            for table in doc.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells]
                    if any(cells):
                        parts.append("\t".join(cells))
            return "\n\n".join(parts)

        def _from_pdf(data: bytes) -> str:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            pages = []
            for page in reader.pages:
                try:
                    pages.append(page.extract_text() or "")
                except Exception:
                    pages.append("")
            return "\n\n".join(p.strip() for p in pages if p.strip())

        ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
        if ext == "docx":
            return _from_docx(data)
        if ext == "pdf":
            return _from_pdf(data)
        if ext in {"md", "markdown", "txt", "text", "json", "csv", "log"}:
            return data.decode("utf-8", errors="replace")
        if ext == "doc":
            raise ValueError("Legacy .doc is not supported — save it as .docx and retry.")
        raise ValueError(f"Unsupported file type '.{ext}' — upload .docx, .pdf, .md or .txt.")

    # Bound the text we hand the describer LLM — the lead of the corpus is enough to
    # characterise an asset, and it keeps the metadata call cheap.

    def _chunk(self, text: str) -> list[str]:
        """Split a document into paragraph-ish chunks (capped length)."""
        text = (text or "").strip()
        if not text:
            return []
        chunks: list[str] = []
        for para in re.split(r"\n\s*\n", text):
            para = para.strip()
            while len(para) > 1200:
                chunks.append(para[:1200])
                para = para[1200:].strip()
            if para:
                chunks.append(para)
        return chunks or [text[:1200]]

    def _point_id(self, collection: str, key: str, chunk_index: int) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{collection}/{key}/{chunk_index}"))

    # Chunks embedded and upserted per round. Embedding a whole upload in one call
    # held every vector (and the model's activations) at once: importing the Book,
    # ~1,500 chunks, got the API worker OOM-killed mid-request.
    _UPSERT_BATCH = 32

    def _upsert_sync(
        self,
        collection: str,
        items: list[tuple],
        recreate: bool = False,
        provenance: dict | None = None,
    ):
        """items: list of (key, chunk_index, text). Returns (vector_dim, n_points)."""
        from qdrant_client.http import models as qm

        if not items:
            return 384, 0
        prov = {k: v for k, v in (provenance or {}).items() if v}
        dim = None
        for start in range(0, len(items), self._UPSERT_BATCH):
            batch = items[start : start + self._UPSERT_BATCH]
            vectors = self._embed_many([t for _, _, t in batch])
            if dim is None:
                dim = len(vectors[0])
                if recreate:
                    try:
                        self.qdrant_client.delete_collection(collection)
                    except Exception:
                        pass
                try:
                    self.qdrant_client.get_collection(collection)
                except Exception:
                    self.qdrant_client.create_collection(
                        collection_name=collection,
                        vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
                    )
            points = [
                qm.PointStruct(
                    id=self._point_id(collection, key, chunk_index),
                    vector=vector,
                    payload={"key": key, "chunk_index": chunk_index, "text": text, **prov},
                )
                for (key, chunk_index, text), vector in zip(batch, vectors, strict=True)
            ]
            self.qdrant_client.upsert(collection_name=collection, points=points)
        return dim, len(items)

    def _summarize(self, documents: list[dict], limit: int = 800) -> str:
        """A short, no-LLM extractive summary for a metadata card: the lead text of the
        first document, capped. The fallback when no describer LLM is available."""
        lead = ""
        for d in documents:
            text = (d.get("text") or "").strip()
            if not lead and text:
                lead = " ".join(text.split())[:limit]
        tail = "…" if len("".join((d.get("text") or "") for d in documents)) > limit else ""
        return (lead + tail).strip()

    async def ingest_documents(self, request: WikiIngestDocumentsRequest) -> dict:
        """Turn uploaded ``documents`` ([{key, text}]) into a knowledge ``doc_wiki`` card.

        ``mode="full"`` (the default) chunks + embeds the text into a Qdrant collection on
        ``connection_laui`` — the card is vector-searchable via ``search_wiki`` and lands in
        the ``Knowledge`` folder. ``mode="metadata"`` stores only an LLM-written semantic
        description (no vectors, no content copy) and lands in the ``Metadata`` folder. In
        metadata mode ``connection_laui`` is optional and, if it names an Anthropic LLM
        connection (``api_key`` + ``model``), is used to write the description; otherwise the
        card falls back to an extractive summary of the lead text.

        The card is filed under ``team_laui`` (the agent team) when given, else the
        connection's project. Returns ``{wiki_laui, mode, doc_count, chunk_count, ...}``.

        ``target_laui`` makes the searchable fields land on an EXISTING doc_wiki row
        instead of minting a new card: chat uploads are already
        doc_wiki items, so creating a second one for the vectors would leave two
        coupled rows per file (which is exactly what ``source_file.wiki_laui`` used
        to point at). The item's identity — name, parent, and its own ``kind`` — is
        left alone; only the collection/summary/stats fields are written."""

        async def _llm_describe(name: str, documents: list[dict]) -> str | None:
            """Best-effort LLM-written semantic description of the uploaded corpus (§3.4 — the
            ``body`` of a description-only card is *what the asset is*, not its text).

            Uses ``conn_content`` as an Anthropic LLM connection (``api_key`` + ``model``). Returns
            ``None`` when no LLM connection is available or the call fails — callers fall back to
            the extractive :func:`_summarize`."""
            _DESCRIBE_CHARS = 6000
            _DESCRIBE_PROMPT = (
                "You are cataloguing a document into a knowledge wiki. Write a concise semantic "
                "description of the document below — what it is, its type/genre, the key topics, "
                "entities, or fields it covers, and any notable caveats or scope limits. Describe "
                "the document; do not reproduce or quote its contents, and do not add a preamble "
                "like 'This document'. 2–4 sentences, plain prose."
            )
            conn_content = {}

            try:
                conn_item = await self.item_orchestrator.search_item(
                    SearchRequest(
                        item_filter=SearchItemsFilter(
                            item_type="connection.anthropic", name="ClaudeApi"
                        ),
                        projection=SearchItemsProjection(include=["content"]),
                    )
                )
                conn_content = getattr(conn_item, "content", {})
            except NotFoundError:
                return None

            api_key = (conn_content or {}).get("api_key")
            model = (conn_content or {}).get("model")
            if not api_key or not model:
                return None

            lead = ""
            for d in documents:
                text = (d.get("text") or "").strip()
                if text:
                    lead += ("\n\n" if lead else "") + text
                if len(lead) >= _DESCRIBE_CHARS:
                    break
            lead = lead[:_DESCRIBE_CHARS].strip()
            if not lead:
                return None

            keys = ", ".join((d.get("key") or "document") for d in documents) or name
            user = f"Document title: {name}\nFile(s): {keys}\n\n---\n{lead}"
            try:
                from anthropic import AsyncAnthropic

                client = AsyncAnthropic(api_key=api_key)
                resp = await client.messages.create(
                    model=model,
                    max_tokens=400,
                    system=_DESCRIBE_PROMPT,
                    messages=[{"role": "user", "content": user}],
                )
                parts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
                desc = "".join(parts).strip()
                return desc or None
            except Exception as e:
                log_error("am", "am.wiki", "ingest", f"{name}: describe LLM failed: {e}")
                return None

        team = await self.item_orchestrator.catalog_service.find_item(request.team_laui)

        folder_model = CreateItem(
            name="Knowledge" if request.mode == IngestMode.FULL else "Metadata",
            item_type="folder.ai",
            parent_laui=request.team_laui,
            account_laui=team.account_laui,
            project_laui=team.project_laui,
        )
        folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(**folder_model.model_dump())
        )

        card: dict = {
            # An uploaded file is unstructured content either way. ``full`` holds the
            # chunked content; ``metadata`` holds only a description (content_mode marks
            # which). We do *not* borrow §3.4 ``structured`` — that means a live-queryable
            # source reached via ``inspect``, which a one-off upload is not.
            "source_kind": "unstructured",
            "content_mode": request.mode,
            "doc_count": len(request.documents),
            "team_laui": request.team_laui,
        }
        card.update(
            {
                "item_type": "doc_wiki",
                "name": request.name,
                "parent_laui": folder,
                "project_laui": team.project_laui,
                "account_laui": team.account_laui,
                "kind": "knowledge",
                "status": "done",
                "tag": "upload",
                "source": request.source or "upload",
                # Provenance root — see documents.py. An ingested source is the
                # start of a chain, not a step in one.
                "created_from": None,
            }
        )

        # User-supplied tags — stamp the ``tags`` list on the card and (when we have a
        # team) soft-link it into ``<team>/tags/<tag>`` so it shows up in the Tags browse.
        clean_tags = sorted({str(x).strip() for x in (request.tags or []) if str(x).strip()})
        if clean_tags:
            card["tags"] = clean_tags

        async def _link_tag_folders(wiki_laui: PydanticObjectId) -> None:
            if not clean_tags:
                return
            tags_folder_model = CreateItem(
                name="tags",
                item_type="folder.ai",
                parent_laui=request.team_laui,
                account_laui=team.account_laui,
                project_laui=team.project_laui,
            )
            tags_folder = await self.item_orchestrator.ensure_item_exists(
                BaseCreateItemRequest(**tags_folder_model.model_dump())
            )
            for t in clean_tags:
                tag_folder_model = CreateItem(
                    name=t,
                    item_type="folder.ai",
                    parent_laui=tags_folder,
                    account_laui=team.account_laui,
                    project_laui=team.project_laui,
                )
                tag_folder = await self.item_orchestrator.ensure_item_exists(
                    BaseCreateItemRequest(**tag_folder_model.model_dump())
                )
                if folder:
                    await self.item_orchestrator.create_link(
                        CreateLinkRequest(parent_laui=tag_folder, child_laui=wiki_laui)
                    )

        if request.mode == IngestMode.METADATA:
            # The body is a *description* of the asset (§3.4), LLM-written when an LLM
            # connection is available, else an extractive fallback.
            description = await _llm_describe(request.name, request.documents)
            described_by = "llm" if description else "extractive"
            if not description:
                description = self._summarize(request.documents) or (
                    f"Metadata card for {len(request.documents)} document(s) — description only, "
                    "no full text stored."
                )
            keys = ", ".join((d.get("key") or "document") for d in request.documents)
            card["body"] = description
            card["content"] = description
            card["summary"] = description
            # §3.4 projection fields, made honest for a taskless description-only upload:
            # there is no live source or sync task, and no embedding in metadata mode.
            card["source_locator"] = f"upload://{keys}" if keys else "upload://"
            card["last_synced_at"] = datetime.now(UTC).isoformat()
            card["freshness_status"] = "fresh"
            card["accuracy_note"] = (
                "Description-only projection of an uploaded document — no content or vectors "
                f"stored, not inspectable and not synced (one-off upload; {described_by} "
                "description). Re-upload to refresh."
            )
            wiki_laui = (
                await self.item_orchestrator.create_item(BaseCreateItemRequest(**card))
            ).item_laui
            await _link_tag_folders(ObjectId(wiki_laui))
            log_info(
                "am",
                "am.wiki",
                "ingest",
                f"{request.name}: metadata card wiki={wiki_laui} description={described_by}",
            )
            return {
                "wiki_laui": wiki_laui,
                "mode": request.mode,
                "doc_count": len(request.documents),
                "described_by": described_by,
            }

        # full mode — chunk + embed
        items: list[tuple] = []
        for d in request.documents:
            key = (d.get("key") or "document").strip() or "document"
            for i, c in enumerate(self._chunk(d.get("text") or "")):
                items.append((key, i, c))
        if not items:
            return {"error": "no text found in the uploaded documents"}

        slug = (
            re.sub(r"[^a-z0-9]+", "_", (request.name or "upload").lower()).strip("_")[:30]
            or "upload"
        )
        coll = request.collection_name or f"upload_{slug}_{uuid.uuid4().hex[:6]}"

        card.update(
            {
                "collection_name": coll,
            }
        )
        if request.source_id:
            card["source_uri"] = f"{request.source or 'upload'}://{request.source_id}"
        # Vectorising ONTO an existing row already knows the laui, so the only reason
        # to write the card before the upsert is to mint one. One save instead of two.
        t0 = time.monotonic()
        wiki_laui = (
            await self.item_orchestrator.create_item(BaseCreateItemRequest(**card))
        ).item_laui
        t_card = time.monotonic() - t0

        provenance = {
            "wiki_laui": wiki_laui,
            "source": request.source or "upload",
            "source_id": request.source_id,
        }
        t0 = time.monotonic()
        try:
            dim, n = await asyncio.to_thread(
                self._upsert_sync,
                coll,
                items,
                request.recreate,
                provenance,
            )
        except Exception as e:
            log_error("am", "am.wiki", "ingest", f"{request.name}: {e}")
            return {"error": str(e), "wiki_laui": wiki_laui}
        t_vec = time.monotonic() - t0

        card.update(
            {
                "chunk_count": n,
                "vector_dim": dim,
                "summary": f"Uploaded {len(request.documents)} document(s), {n} chunks — searchable via search_wiki.",
            }
        )
        t0 = time.monotonic()
        wiki_laui = (
            await self.item_orchestrator.create_item(BaseCreateItemRequest(**card))
        ).item_laui
        await _link_tag_folders(ObjectId(wiki_laui))
        t_card += time.monotonic() - t0
        log_info(
            "am",
            "am.wiki",
            "ingest",
            f"{request.name}: collection={coll} chunks={n} wiki={wiki_laui} "
            f"embed+upsert={t_vec * 1000:.0f}ms catalog={t_card * 1000:.0f}ms",
        )
        return {
            "wiki_laui": wiki_laui,
            "mode": request.mode,
            "collection_name": coll,
            "doc_count": len(request.documents),
            "chunk_count": n,
            "vector_dim": dim,
        }

    async def ingest_files(self, request: WikiIngestFilesRequest):
        documents: list[dict] = []

        for f in request.files:
            data = await f.read()
            if not data:
                continue
            try:
                # python-docx/pypdf are synchronous and can chew through a big file
                # for seconds — off the event loop, or one upload stalls the worker.
                text = await asyncio.to_thread(self.extract_text, f.filename or "document", data)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            if text.strip():
                documents.append({"key": f.filename or "document", "text": text})

        if request.pasted.strip():
            documents.append({"key": "pasted.txt", "text": request.pasted})

        if not documents:
            raise HTTPException(status_code=400, detail="No readable text in the uploaded files.")

        return await self.ingest_documents(
            WikiIngestDocumentsRequest(
                **request.model_dump(exclude={"tags"}),
                documents=documents,
                tags=[t.strip() for t in request.tags.split(",") if t.strip()],
            )
        )

    def _add_inline(self, paragraph, text: str):
        """Add ``text`` to a python-docx paragraph, honouring **bold**, *italic*, `code`."""
        pos = 0
        for m in INLINE.finditer(text):
            if m.start() > pos:
                paragraph.add_run(text[pos : m.start()])
            run = paragraph.add_run(
                m.group("b") or m.group("b2") or m.group("i") or m.group("i2") or m.group("c")
            )
            if m.group("b") or m.group("b2"):
                run.bold = True
            elif m.group("i") or m.group("i2"):
                run.italic = True
            elif m.group("c"):
                run.font.name = "Courier New"
            pos = m.end()
        if pos < len(text):
            paragraph.add_run(text[pos:])

    def md_to_docx(self, markdown_text: str, title: str | None = None) -> bytes:
        """Render Markdown to a ``.docx`` byte string (headings, lists, code, inline styles)."""
        from docx import Document

        doc = Document()
        if title:
            doc.add_heading(title, level=0)

        lines = (markdown_text or "").replace("\r\n", "\n").split("\n")
        in_code = False
        code_buf: list[str] = []
        for raw in lines:
            line = raw.rstrip()
            fence = line.strip().startswith("```")
            if fence:
                if in_code:
                    p = doc.add_paragraph()
                    run = p.add_run("\n".join(code_buf))
                    run.font.name = "Courier New"
                    code_buf = []
                in_code = not in_code
                continue
            if in_code:
                code_buf.append(raw)
                continue

            if not line.strip():
                continue
            h = re.match(r"^(#{1,6})\s+(.*)$", line)
            if h:
                doc.add_heading(h.group(2).strip(), level=min(len(h.group(1)), 4))
                continue
            m = re.match(r"^\s*[-*+]\s+(.*)$", line)
            if m:
                self._add_inline(doc.add_paragraph(style="List Bullet"), m.group(1))
                continue
            m = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
            if m:
                self._add_inline(doc.add_paragraph(style="List Number"), m.group(1))
                continue
            if re.match(r"^\s*([-*_])\s*(\1\s*){2,}$", line):  # horizontal rule
                continue
            self._add_inline(doc.add_paragraph(), line.strip())

        if in_code and code_buf:
            doc.add_paragraph().add_run("\n".join(code_buf)).font.name = "Courier New"

        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    def md_to_pdf(self, markdown_text: str, title: str | None = None) -> bytes:
        """Render Markdown to a ``.pdf`` byte string via Markdown → HTML → xhtml2pdf."""
        import markdown as md
        from xhtml2pdf import pisa

        html_body = md.markdown(markdown_text or "", extensions=["extra", "sane_lists", "nl2br"])
        heading = f"<h1>{title}</h1>" if title else ""
        html = (
            f"<html><head><style>{PDF_CSS}</style></head><body>{heading}{html_body}</body></html>"
        )

        buf = io.BytesIO()
        result = pisa.CreatePDF(src=html, dest=buf, encoding="utf-8")
        if result.err:
            raise ValueError("PDF rendering failed")
        return buf.getvalue()

    def render(self, request: ExportDocRequest) -> tuple[bytes, str]:
        """Render an agent-drafted Markdown document to a downloadable DOCX or PDF.

        The AI writes deliverables as Markdown (``doc_wiki.body``); business users want to
        hand those out as Word / PDF. We render server-side — higher fidelity than any
        browser exporter and no multi-MB JS libraries on the client. ``.docx`` is built
        straight from Markdown with ``python-docx``; ``.pdf`` goes Markdown → HTML
        (``markdown``) → PDF (``xhtml2pdf``).

        Return ``(bytes, media_type)`` for ``fmt`` in {``docx``, ``pdf``}."""
        markdown_text, title = request.markdown, request.title
        if request.format == FileFormat.DOCX:
            return self.md_to_docx(markdown_text, title), (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            )
        return self.md_to_pdf(markdown_text, title), "application/pdf"

    # Copyright (c) 2026 LeastAction Labs, Inc.
    # This file is part of LeastAction and is licensed under the
    # LeastAction Sustainable Use License (see LICENSE.md) or, for files
    # marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
    # Use of this file outside those terms is not permitted.
    """doc_wiki write side — the Scroll-feed writeback (``agent_design.md`` §3.4).

    A ``doc_wiki`` card flows source -> manager -> agent -> output. When an agent
    finishes work on a card it calls ``update_wiki`` to:

      * stamp the **source** card's ``status`` / ``thread_laui`` (so the feed moves
        Feed -> Done and shows what's happening), and/or
      * **append a deliverable version** of the work — a new ``doc_wiki`` kept as
        history under a **per-source folder** (``<source>/<source>_v<n>_<date>``) and
        **soft-linked back to the source** card so ``get_children(source)`` lists every
        revision. Versions are *appended*, never overwritten (a will may go through
        many revisions).

    The version's structural parent is the folder (so the folder-parent nesting rule
    is satisfied with no core change); the source->version relationship is the soft
    link. Mirrors the co-location + clean-id patterns in ``skill/refine.py`` and
    ``memory/catalog_store.py``. Acts as the calling user (worker token).
    """

    from datetime import datetime, timezone, UTC

    from src.core.am.config import AMConfig
    from src.common.logger.logger import log_error, log_info

    def _base_name(self, name: str) -> str:
        """Folder / version base from a source name — drop a trailing file extension
        (``mikes_trust_will.md`` -> ``mikes_trust_will``)."""
        name = (name or "wiki").strip()
        if "." in name and len(name.rsplit(".", 1)[-1]) <= 5:
            name = name.rsplit(".", 1)[0]
        return name or "wiki"

    def _upsert_payload(self, source: dict, **overrides) -> dict:
        """Build a flat catalog payload without mutating the source or erasing fields
        when an optional override is omitted (None)."""
        return {**source, **{k: v for k, v in overrides.items() if v is not None}}

    async def update_wiki(self, request: WikiUpdateRequest) -> dict:
        """Stamp the source card and/or append a deliverable version.

        ``child`` (optional): ``{name?, summary?, content?, kind?, tag?, status?}`` — when
        given, a new version ``doc_wiki`` is appended under the source's per-source
        folder and soft-linked to the source. Returns
        ``{status, wiki_laui, version_laui, version}``.
        """
        child = None
        if request.child_name or request.child_summary or request.child_content:
            child = {
                "name": request.child_name,
                "summary": request.child_summary,
                "content": request.child_content,
                "kind": request.child_kind,
                "tag": request.child_tag,
                "status": request.child_status,
            }
        source = await self.item_orchestrator.catalog_service.find_item(request.wiki_laui)
        if source.item_type != "doc_wiki":
            raise InvalidArgumentError("the wiki_laui should be of item_type doc_wiki")

        # validate step changes before writing anything
        existing_steps = getattr(source, "steps", []) or []
        new_steps = (
            self.merge_steps(existing_steps, request.steps) if request.steps is not None else None
        )
        if request.step:
            try:
                new_steps = self.report_step(
                    new_steps if new_steps is not None else existing_steps,
                    request.step,
                    request.step_status,
                    request.step_result,
                    get_thread_laui(),
                )
            except ValueError as e:
                return {"status": "error", "wiki_laui": request.wiki_laui, "detail": str(e)}

        containing_folder = source.parent_laui
        version_laui = None
        version_no = None

        if child:
            # Revisions are monotonic. Prefer the latest version's revision when one
            # exists; otherwise start at revision 1.
            latest_revision = getattr(source, "revision", 0) or 0
            latest_version_laui = getattr(source, "latest_version_laui", None)
            if latest_version_laui:
                latest_version = await self.item_orchestrator.catalog_service.find_item(
                    ObjectId(str(latest_version_laui))
                )
                latest_revision = (
                    getattr(latest_version, "revision", latest_revision) or latest_revision
                )
            version_no = int(latest_revision) + 1
            base = self._base_name(source.name)
            # per-source versions folder, co-located next to the source card
            folder_item_model = CreateItem(
                name=base,
                parent_laui=containing_folder,
                item_type="folder.ai",
                project_laui=source.project_laui,
                account_laui=source.account_laui,
            )
            folder = await self.item_orchestrator.ensure_item_exists(
                BaseCreateItemRequest(**folder_item_model.model_dump())
            )
            vname = (child.get("name") or "").strip() or f"{base}"
            vname += str(ObjectId())
            res = await self.item_orchestrator.create_item(
                BaseCreateItemRequest(
                    **{
                        "item_type": "doc_wiki",
                        "name": vname,
                        "parent_laui": str(folder),
                        "project_laui": source.project_laui,
                        "account_laui": source.account_laui,
                        "kind": child.get("kind") or "deliverable",
                        "status": child.get("status") or "needs_review",
                        "tag": child.get("tag") or getattr(source, "tag", ""),
                        "summary": child.get("summary"),
                        "body": child.get("content"),  # the full drafted document (large field)
                        "source_wiki_laui": str(request.wiki_laui),
                        "revision": version_no,
                    }
                )
            )
            version_laui = res.item_laui
            # soft-link the version under the source so get_children(source) lists it
            await self.item_orchestrator.create_link(
                CreateLinkRequest(parent_laui=request.wiki_laui, child_laui=ObjectId(version_laui))
            )

        # stamp the source card (status / thread link / agent / latest version pointer)
        if (
            request.status
            or request.thread_laui
            or request.assigned_agent_laui
            or version_laui
            or new_steps is not None
        ):
            await self.item_orchestrator.create_item(
                BaseCreateItemRequest(
                    **self._upsert_payload(
                        source.model_dump(),
                        status=request.status,
                        # the doc_wiki schema stores these as strings; an ObjectId
                        # here fails serialisation (500) and the card is never stamped
                        thread_laui=str(request.thread_laui) if request.thread_laui else None,
                        assigned_agent_laui=str(request.assigned_agent_laui)
                        if request.assigned_agent_laui
                        else None,
                        latest_version_laui=version_laui,
                        steps=new_steps,
                        step=request.step,
                        step_status=request.step_status,
                        step_result=request.step_result,
                    )
                )
            )

        # if this revision resolved change-request(s), stamp provenance (for merge).
        # A single revision can resolve many CRs (the "act on all open requests" batch).
        resolved = [c for c in (request.cr_lauis or [])]
        if request.cr_laui:
            resolved.append(request.cr_laui)
        if version_no:
            for c in resolved:
                await self._resolve_cr(c, version_no)

        return {
            "status": request.status or getattr(source, "status"),
            "wiki_laui": str(request.wiki_laui),
            "version_laui": version_laui,
            "revision": version_no,
            # as strings: ObjectIds here fail the JSON response after the save has
            # already happened, so the agent saw an error and saved again and again
            "resolved_crs": [str(c) for c in resolved],
        }

    def _norm(self, title) -> str:
        """Heading/title comparison key — the UI sees rendered text, so drop inline
        markdown emphasis and collapse whitespace."""
        return " ".join(re.sub(r"[*_`]", "", str(title or "")).split()).lower()

    def merge_steps(self, old: list[dict], declared: list) -> list[dict]:
        """New ordered step list from a (re)declaration; a step whose title matches an
        existing one keeps its id and state, a new title starts ``pending``."""
        by_title = {self._norm(s.get("title")): s for s in old}
        used = {s.get("id") for s in old}
        seq = len(old)
        out, seen = [], set()
        for d in declared:
            title = str((d.get("title") if isinstance(d, dict) else d) or "").strip()
            if not title or self._norm(title) in seen:
                continue
            seen.add(self._norm(title))
            prev = by_title.get(self._norm(title))
            if prev:
                s = {**prev, "title": title}
            else:
                seq += 1
                while f"s{seq}" in used:
                    seq += 1
                used.add(f"s{seq}")
                s = {"id": f"s{seq}", "title": title, "status": "pending"}
            if isinstance(d, dict) and d.get("agent_laui"):
                s["agent_laui"] = str(d["agent_laui"])
            out.append(s)
        return out

    def step_section(self, body: str, title: str) -> str:
        """The markdown under the heading matching ``title``, up to the next # / ## heading."""
        heads = list(HEADING.finditer(body or ""))
        for i, m in enumerate(heads):
            if self._norm(m.group(1)) == self._norm(title):
                end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
                return body[m.end() : end].strip()
        return ""

    def check_approvable(
        self, steps: list[dict], step_id: str, open_anchors: set[str], thread_terminal: bool = False
    ) -> int:
        """Index of ``step_id`` if a human may approve it now, else ValueError (why).
        Sequential: every earlier step must be done."""
        idx = next((i for i, s in enumerate(steps) if s.get("id") == step_id), None)
        if idx is None:
            raise ValueError("step not found")
        s = steps[idx]
        st = s.get("status") or "pending"
        if st == "done":
            raise ValueError("step is already done")
        if st == "approved":
            raise ValueError("step is already approved — it runs after the step before it")
        if st == "running" and not thread_terminal:
            raise ValueError("step is already running")
        blocked = next((p for p in steps[:idx] if p.get("status") != "done"), None)
        if blocked:
            raise ValueError(f'waiting on "{blocked.get("title")}"')
        if self._norm(s.get("title")) in open_anchors:
            raise ValueError("step has an open change request — wait for the revision")
        return idx

    def report_step(
        self,
        steps: list[dict],
        title: str,
        status: str | None,
        result: str | None,
        thread_laui: str,
    ) -> list[dict]:
        """Apply an agent run's step outcome. Only an agent thread may report, only for a
        human-approved step (``running``, or ``approved`` = queued behind it in an
        "approve remaining" run), and only the run started for it. ``done`` advances the
        next queued step to ``running``; ``failed`` returns the queued ones to ``pending``."""
        if status not in ("done", "failed"):
            raise ValueError("step_status must be 'done' or 'failed'")
        if not thread_laui:
            raise ValueError("a step result is reported by the agent run executing it")
        idx = next(
            (i for i, s in enumerate(steps) if self._norm(s.get("title")) == self._norm(title)),
            None,
        )
        if idx is None:
            raise ValueError(f'no step titled "{title}"')
        s = steps[idx]
        if s.get("status") not in ("running", "approved"):
            raise ValueError(
                f'step "{title}" is {s.get("status") or "pending"} — only an approved step can be '
                "reported (a person approves steps in the UI)"
            )
        if s.get("thread_laui") and s["thread_laui"] != thread_laui:
            raise ValueError(f'step "{title}" is being executed by another run')
        out = [dict(x) for x in steps]
        out[idx] = {
            **s,
            "status": status,
            "result": result or "",
            "thread_laui": thread_laui,
            "finished_at": datetime.now(UTC).isoformat(),
        }
        queued = [i for i in range(idx + 1, len(out)) if out[i].get("status") == "approved"]
        if status == "done" and queued:
            out[queued[0]]["status"] = "running"
        elif status == "failed":
            for i in queued:
                out[i] = {**out[i], "status": "pending", "approved_by": None, "approved_at": None}
        return out

    def _step_prompt(
        self,
        wiki_laui: str,
        card: dict,
        version: dict,
        steps: list[dict],
        idxs: list[int],
        user_laui: str,
    ) -> str:
        body = str(version.get("body") or "")
        earlier = (
            "\n".join(
                f"- {p.get('title')}: {p.get('result') or '(no result recorded)'}"
                for p in steps[: idxs[0]]
            )
            or "(none — this is the first step)"
        )
        specs = "\n\n".join(
            f'STEP {i + 1} of {len(steps)}: "{steps[i].get("title")}"\n'
            f"---- spec (verbatim from the plan) ----\n"
            f"{self.step_section(body, steps[i].get('title')) or '(heading not found — read the document)'}"
            for i in idxs
        )
        one = len(idxs) == 1
        what = "ONE approved step" if one else f"{len(idxs)} approved steps, in order,"
        then = (
            ""
            if one
            else " before starting the next one. If a step fails, report it failed and STOP"
        )
        return (
            f"You are executing {what} of the plan in doc_wiki {wiki_laui} "
            f"(revision {version.get('revision') or '?'}). Approved by user {user_laui}.\n\n"
            f"{specs}\n\n"
            f"---- results of earlier steps ----\n{earlier}\n"
            f"---------------------------------------\n"
            f"Do exactly {'this step' if one else 'these steps'} and nothing from later steps. The full plan is "
            f"doc_wiki {card.get('latest_version_laui') or wiki_laui} — read it with get_catalog_item if needed. "
            f"After EACH step (done or failed) call:\n"
            f'update_wiki(wiki_laui="{wiki_laui}", step=<its title>, step_status="done" or "failed", '
            f"step_result=<what you created/ran: item lauis, tables, row counts, checks passed/failed, "
            f"anything you could not verify>){then}.\n"
            f"Report failure as failure — never claim success you did not verify."
        )

    async def approve_step(
        self,
        wiki_laui: PydanticObjectId,
        step_id: str,
        user_laui: str,
        *,
        thread_terminal: bool = False,
        all_remaining: bool = False,
    ) -> dict:
        """Human approval: gate ``step_id`` (sequential) and mark it ``running`` — with
        ``all_remaining``, every later not-done step too, as ``approved`` (queued; each
        starts when the one before reports done). Returns the run to start —
        ``{steps, step_ids, agent_laui, prompt}``. ValueError when not approvable. The
        caller starts the run and stamps its thread with ``set_step_thread``."""
        card = await self.item_orchestrator.catalog_service.find_item(wiki_laui)
        if card.item_type != "doc_wiki":
            raise ValueError("doc_wiki not found")
        card = card.model_dump()
        steps = list(card.get("steps") or [])
        cr_items = (
            await self.item_orchestrator.get_items(
                GetItemsFilter(
                    item_laui=wiki_laui,
                    parent_or_child="child",
                    item_type="doc_cr",
                    per_page=200,
                )
            )
        ).get("items") or []
        crs = [node.get("item", node) for node in cr_items if isinstance(node, dict)]
        open_anchors = {self._norm(c.get("anchor")) for c in crs if c.get("status") == "open"}
        idx = self.check_approvable(steps, step_id, open_anchors, thread_terminal)
        idxs = [idx]
        if all_remaining:
            idxs += [i for i in range(idx + 1, len(steps)) if steps[i].get("status") != "done"]
            revising = next(
                (steps[i] for i in idxs if self._norm(steps[i].get("title")) in open_anchors), None
            )
            if revising:
                raise ValueError(
                    f'"{revising.get("title")}" has an open change request — wait for the revision'
                )
        agent_laui = steps[idx].get("agent_laui") or card.get("assigned_agent_laui")
        if not agent_laui:
            raise ValueError("no agent assigned to this document")
        version = {}
        if card.get("latest_version_laui"):
            version = (
                await self.item_orchestrator.catalog_service.find_item(
                    ObjectId(card["latest_version_laui"])
                )
            ).model_dump()
        now = datetime.now(UTC).isoformat()
        for n, i in enumerate(idxs):
            steps[i] = {
                **steps[i],
                "status": "running" if n == 0 else "approved",
                "result": "",
                "thread_laui": "",
                "finished_at": None,
                "approved_by": user_laui,
                "approved_at": now,
                "approved_revision": version.get("revision"),
            }
        await self.item_orchestrator.create_item(
            BaseCreateItemRequest(**self._upsert_payload(card, steps=steps))
        )
        ids = [steps[i]["id"] for i in idxs]
        log_info("am", "am.wiki", "approve_step", f"wiki={wiki_laui} steps={ids} by={user_laui}")
        return {
            "steps": steps,
            "step_ids": ids,
            "agent_laui": str(agent_laui),
            "prompt": self._step_prompt(str(wiki_laui), card, version, steps, idxs, user_laui),
        }

    async def set_step_thread(
        self, wiki_laui: str, step_ids: list[str], thread_laui: str
    ) -> list[dict]:
        """Stamp the run started for approved step(s); returns the card's steps."""
        card = await self.item_orchestrator.catalog_service.find_item(ObjectId(wiki_laui))
        steps = [
            {**s, "thread_laui": thread_laui} if s.get("id") in step_ids else s
            for s in getattr(card, "steps", [])
        ]
        await self.item_orchestrator.create_item(
            BaseCreateItemRequest(**self._upsert_payload(card.model_dump(), steps=steps))
        )
        return steps

    async def fail_step(self, wiki_laui: str, step_ids: list[str], reason: str) -> None:
        """Approved step(s) whose run could not start: the first failed, the rest back to pending."""
        card = await self.item_orchestrator.catalog_service.find_item(ObjectId(wiki_laui))
        steps = []
        if not step_ids:
            raise ValueError("step_ids must contain at least one step id")
        for s in getattr(card, "steps", []) or []:
            if s.get("id") == step_ids[0]:
                s = {**s, "status": "failed", "result": reason}
            elif s.get("id") in step_ids:
                s = {**s, "status": "pending"}
            steps.append(s)
        await self.item_orchestrator.create_item(
            BaseCreateItemRequest(**self._upsert_payload(card.model_dump(), steps=steps))
        )

    # ---------------------------------------------------------------------------
    # Tags — cross-cutting, faceted browse. A tag soft-links a card into
    # ``<team>/tags/<tag>`` (co-located folder), so the same card is reachable both
    # from its parent folder and from any of its tags. The card also carries the tag
    # list (``tags``) for display + so the AI can summarise a tag's contents.
    # ---------------------------------------------------------------------------

    async def add_tag(self, request: WikiTagRequest) -> dict:
        """Add ``tag`` to a card: stamp the ``tags`` list and soft-link the card into
        ``<team>/tags/<tag>``. Returns {tags}."""

        tag = (request.tag or "").strip()
        source = await self.item_orchestrator.catalog_service.find_item(request.wiki_laui)
        if source.item_type != "doc_wiki" or not tag or not request.team_laui:
            raise InvalidArgumentError("")

        tags_folder_item_model = CreateItem(
            name="tags",
            parent_laui=request.team_laui,
            account_laui=source.account_laui,
            project_laui=source.project_laui,
            item_type="folder.ai",
        )
        tags_folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(**tags_folder_item_model.model_dump())
        )

        tag_folder_item_model = CreateItem(
            name=tag,
            parent_laui=tags_folder,
            account_laui=source.account_laui,
            project_laui=source.project_laui,
            item_type="folder.ai",
        )
        tag_folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(**tag_folder_item_model.model_dump())
        )

        await self.item_orchestrator.create_link(
            CreateLinkRequest(parent_laui=tag_folder, child_laui=request.wiki_laui)
        )

        tags = sorted({*(getattr(source, "tags", [])), tag})
        await self.item_orchestrator.create_item(
            BaseCreateItemRequest(**self._upsert_payload(source.model_dump(), tags=tags))
        )
        return {"status": "ok", "wiki_laui": str(request.wiki_laui), "tags": tags}

    async def remove_tag(self, request: WikiTagRequest) -> dict | None:
        """Remove ``tag`` from a card: drop the ``tags`` entry and unlink the card from
        ``<team>/tags/<tag>`` (the doc itself is untouched). Returns {tags}."""
        tag = (request.tag or "").strip()
        source = await self.item_orchestrator.catalog_service.find_item(request.wiki_laui)
        if source.item_type != "doc_wiki" or not tag or not request.team_laui:
            raise InvalidArgumentError("")

        if request.team_laui:
            try:
                tags_folder = await self.item_orchestrator.search_item(
                    SearchRequest(
                        item_filter=SearchItemsFilter(
                            item_type="folder.ai", name="tags", parent_laui=request.team_laui
                        )
                    )
                )
                try:
                    tag_folder = await self.item_orchestrator.search_item(
                        SearchRequest(
                            item_filter=SearchItemsFilter(
                                item_type="folder.ai",
                                name=tag,
                                parent_laui=ObjectId(tags_folder.laui),
                            )
                        )
                    )
                    await self.item_orchestrator.delete_item(
                        DeleteItemRequest(
                            item_laui=request.wiki_laui, parent_laui=ObjectId(tag_folder.laui)
                        )
                    )
                except NotFoundError:
                    pass
            except NotFoundError:
                pass
        tags = [t for t in getattr(source, "tags", []) if t != tag]
        await self.item_orchestrator.create_item(
            BaseCreateItemRequest(**self._upsert_payload(source.model_dump(), tags=tags))
        )
        return {"status": "ok", "wiki_laui": str(request.wiki_laui), "tags": tags}

    # ---------------------------------------------------------------------------
    # Requests — the ingestion primitive. A connector (Jira / Slack / email / …) turns
    # an external item into a doc_wiki request card in the team's Requests folder.
    # Idempotent on (source, source_ref) so re-syncs never duplicate.
    # ---------------------------------------------------------------------------

    async def create_request(self, request: WikiCreateRequest) -> dict:
        """Create (or refresh) a request card under ``<team>/Requests``. If a card with
        the same (source, source_ref) already exists its content is refreshed and it is
        returned with ``created: False`` (status untouched). ``source_url`` is an optional
        link back to the origin (e.g. the GitHub issue) the UI renders as a source header.
        Returns ``{status: ok|exists|error, wiki_laui, created}``."""

        team = await self.item_orchestrator.catalog_service.find_item(request.team_laui)

        requests_folder_model = CreateItem(
            item_type="folder.ai",
            name="Requests",
            parent_laui=request.team_laui,
            project_laui=team.project_laui,
            account_laui=team.account_laui,
        )
        rf = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(**requests_folder_model.model_dump())
        )
        payload = {
            "item_type": "doc_wiki",
            "parent_laui": rf,
            "project_laui": team.project_laui,
            "account_laui": team.account_laui,
            "kind": "request",
            **request.model_dump(exclude_none=True),
        }
        payload["name"] = request.name[:240]
        # Stamp tags at create time: add_tag below re-reads the fresh card and silently
        # no-ops when that read misses, which left cards untagged so tag rules
        # (e.g. Slack "mention" -> agent) never fired. add_tag still files the tag links.

        tags = payload.get("tags") or []
        tags = sorted({str(t).strip() for t in tags if str(t).strip()})
        if tags:
            payload["tags"] = tags

        # Idempotency: a card already filed for this (source, source_ref) is refreshed in
        # place (content only: status untouched, name kept so the upsert pk holds) and
        # reported as not created, so post-sync agent rules never fire on it twice.
        # Without this a re-sync (or a Slack lookback overlap) re-answered every mention.
        if request.source_ref:
            hit = await self._requests_in(rf, source=request.source, source_ref=request.source_ref)
            if hit:
                payload.pop("status", None)
                payload["name"] = hit[0].name or payload["name"]
                await self.item_orchestrator.create_item(BaseCreateItemRequest(**payload))
                return {"status": "exists", "wiki_laui": str(hit[0].laui), "created": False}
            # The upsert pk is the name, so a different message with the same text
            # ("@bot summarize", "Re: X") would overwrite that card on every sync.
            if any(
                i.name == payload["name"] for i in await self._requests_in(rf, name=payload["name"])
            ):
                payload["name"] = f"{payload['name'][:220]} [{request.source_ref[-16:]}]"

        res = await self.item_orchestrator.create_item(BaseCreateItemRequest(**payload))
        laui = res.item_laui
        for t in tags:
            await self.add_tag(
                WikiTagRequest(tag=t, wiki_laui=ObjectId(laui), team_laui=request.team_laui)
            )
        return {"status": "ok", "wiki_laui": laui, "created": True}

    async def _requests_in(self, folder, **fields) -> list:
        """doc_wiki cards in ``folder`` matching ``fields`` (any item field)."""
        result = await self.item_orchestrator.search(
            SearchRequest(
                item_filter={"item_type": "doc_wiki", "parent_laui": str(folder), **fields},
                projection=SearchItemsProjection(include=["laui", "name"]),
            )
        )
        return list(getattr(result, "items", None) or [])

    # ---------------------------------------------------------------------------
    # Change requests (CR) — Part 1 of CR -> merge -> finalize (agent_design §UX #5)
    # ---------------------------------------------------------------------------

    async def update_cr(self, cr_laui: PydanticObjectId, **overrides) -> PydanticObjectId | None:
        """Upsert fields on a doc_cr (status / thread_laui / assigned_agent_laui / …)."""
        cr = await self.item_orchestrator.catalog_service.find_item(cr_laui)
        if cr.item_type != "doc_cr":
            return None
        await self.item_orchestrator.create_item(
            BaseCreateItemRequest(**self._upsert_payload(cr.model_dump(), **overrides))
        )
        return cr_laui

    async def _resolve_cr(self, cr_laui: PydanticObjectId, revision: int) -> None:
        await self.update_cr(cr_laui, status="addressed", resolved_in_revision=revision)

    async def create_cr(self, request: WikiCRRequest) -> str:
        """Create a change-request (doc_cr) anchored to a span of a card's deliverable,
        co-located in the per-source folder and soft-linked to the source card."""
        source = await self.item_orchestrator.catalog_service.find_item(request.wiki_laui)
        if source.item_type != "doc_wiki":
            raise InvalidArgumentError("the wiki_laui item must be of item_type doc_wiki")
        base = self._base_name(source.name)
        folder_item_model = CreateItem(
            name=base,
            item_type="folder.ai",
            parent_laui=source.parent_laui,
            account_laui=source.account_laui,
            project_laui=source.project_laui,
        )
        folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(**folder_item_model.model_dump())
        )
        excerpt = (
            (request.anchor or request.instruction or "comment").strip().replace("\n", " ")[:60]
        )
        res = await self.item_orchestrator.create_item(
            BaseCreateItemRequest(
                **{
                    "item_type": "doc_cr",
                    "name": (excerpt or "comment") + " · " + uuid.uuid4().hex[:4],
                    "parent_laui": folder,
                    "project_laui": source.project_laui,
                    "account_laui": source.account_laui,
                    "anchor": request.anchor,
                    "instruction": request.instruction,
                    "status": "open",
                    # string columns in the doc_cr schema (an ObjectId here is a 500)
                    "source_wiki_laui": str(request.wiki_laui),
                    "target_revision": request.target_revision,
                    "assigned_agent_laui": str(request.agent_laui) if request.agent_laui else None,
                }
            )
        )
        cr_laui = res.item_laui
        await self.item_orchestrator.create_link(
            CreateLinkRequest(parent_laui=request.wiki_laui, child_laui=ObjectId(cr_laui))
        )
        return cr_laui


from fastapi import Request


def get_wiki_service(request: Request) -> WikiService:
    return request.app.state.wiki_service
