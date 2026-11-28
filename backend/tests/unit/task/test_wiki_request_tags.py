"""create_request stamps tags on the card at create time, so a tag rule still matches
when the follow-up add_tag read misses the fresh card; and is idempotent on
(source, source_ref), so a re-sync never re-fires agent rules on an existing card."""

import asyncio

"""Request cards: tags are stamped at create time, and a re-synced message refreshes
its card instead of filing (and answering) it twice."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from bson import ObjectId

from src.core.am.wiki.api_request import WikiCreateRequest
from src.core.am.wiki.service import WikiService

TEAM, RF = ObjectId(), ObjectId()


def _service(existing, same_name=()):
    created = []
    searches = [list(existing), list(same_name)]  # 1st: by source_ref, 2nd: by name

    async def search(request):
        return SimpleNamespace(items=searches.pop(0))

    async def create_item(request):
        created.append(request.model_dump())
        return SimpleNamespace(item_laui=str(ObjectId()))

    svc = WikiService.__new__(WikiService)
    svc.item_orchestrator = MagicMock()
    svc.item_orchestrator.catalog_service.find_item = AsyncMock(
        return_value=SimpleNamespace(project_laui=ObjectId(), account_laui=ObjectId())
    )
    svc.item_orchestrator.ensure_item_exists = AsyncMock(return_value=RF)
    svc.item_orchestrator.search = AsyncMock(side_effect=search)
    svc.item_orchestrator.create_item = AsyncMock(side_effect=create_item)
    svc.add_tag = AsyncMock()
    return svc, created


def _request(**kw):
    return WikiCreateRequest(team_laui=TEAM, source="slack", **kw)


def test_create_request_stamps_tags():
    svc, created = _service([])
    res = asyncio.run(
        svc.create_request(_request(source_ref="C:1", name="q", tags=["slack", "mention", " "]))
    )
    assert res["created"] and created[0]["tags"] == ["mention", "slack"]
    assert svc.add_tag.await_count == 2


def test_create_request_existing_is_not_created():
    svc, created = _service([SimpleNamespace(laui="w0", name="old")])
    res = asyncio.run(
        svc.create_request(_request(source_ref="C:1", name="q edited", tags=["slack"]))
    )
    assert res == {"status": "exists", "wiki_laui": "w0", "created": False}
    # content refreshed in place: same name (pk), status left alone, no tag re-filing
    assert len(created) == 1 and created[0]["name"] == "old" and "status" not in created[0]
    svc.add_tag.assert_not_awaited()


def test_create_request_same_name_other_item_gets_distinct_name():
    svc, created = _service([], same_name=[SimpleNamespace(laui="w0", name="summarize")])
    res = asyncio.run(svc.create_request(_request(source_ref="C:2", name="summarize")))
    assert res["created"] and created[0]["name"] == "summarize [C:2]"
