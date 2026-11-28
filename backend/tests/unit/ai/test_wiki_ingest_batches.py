# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Ingest embeds and upserts in bounded batches, so a large upload cannot hold
every vector at once (importing the Book OOM-killed the API worker)."""

from unittest.mock import MagicMock

import numpy as np

from src.core.am.wiki.service import WikiService


def test_upsert_embeds_in_batches_and_keeps_every_chunk():
    service = WikiService.__new__(WikiService)
    service.embedding_model = MagicMock()
    service.embedding_model.embed.side_effect = lambda texts: [np.ones(4) for _ in texts]
    service.qdrant_client = MagicMock()
    service.qdrant_client.get_collection.side_effect = Exception("missing")

    items = [("doc", i, f"chunk {i}") for i in range(WikiService._UPSERT_BATCH * 2 + 5)]
    dim, n = service._upsert_sync("book", items, recreate=True, provenance={"source": "book"})

    assert (dim, n) == (4, len(items))
    batch_sizes = [len(call.args[0]) for call in service.embedding_model.embed.call_args_list]
    assert max(batch_sizes) <= WikiService._UPSERT_BATCH
    assert sum(batch_sizes) == len(items)
    upserted = [
        p for call in service.qdrant_client.upsert.call_args_list for p in call.kwargs["points"]
    ]
    assert [p.payload["chunk_index"] for p in upserted] == list(range(len(items)))
    assert all(p.payload["source"] == "book" for p in upserted)
    # The collection is recreated once, not once per batch.
    service.qdrant_client.delete_collection.assert_called_once_with("book")
    service.qdrant_client.create_collection.assert_called_once()
