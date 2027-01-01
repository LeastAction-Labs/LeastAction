# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Per-worker bootstrap for the AM Celery worker.

Mirrors ``src.core.celery.worker_init``: each worker process gets its own
asyncio loop, a core ``APIClient`` (HTTP back to MW for catalog reads), a Mongo
client for AM-owned collections, and the thread/checkpoint services.
"""

import asyncio

from celery import signals
from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from src.common.config import Config
from src.common.logger.logger import initialize_logger
from src.core.am.celery.proxy.thread import ThreadProxy
from src.core.am.checkpoint.repo import CheckpointRepository
from src.core.am.config import AMConfig
from src.core.celery.client import APIClient
from src.core.db.service import create_mongo_client

initialize_logger(Config())

_worker_loop: asyncio.AbstractEventLoop | None = None
_api_client: APIClient | None = None
_thread_manager: ThreadProxy | None = None
_am_config: AMConfig | None = None
_lg_mongo_client: MongoClient | None = None
_lg_checkpointer: MongoDBSaver | None = None


def get_worker_loop() -> asyncio.AbstractEventLoop:
    if _worker_loop is None:
        raise RuntimeError("AM worker loop not initialized — run inside a Celery worker process.")
    return _worker_loop


def get_api_client() -> APIClient:
    if _api_client is None:
        raise RuntimeError("AM API client not initialized — run inside a Celery worker process.")
    return _api_client


def get_thread_manager() -> ThreadProxy:
    if _thread_manager is None:
        raise RuntimeError(
            "AM thread manager not initialized — run inside a Celery worker process."
        )
    return _thread_manager


def get_checkpoint_store() -> CheckpointRepository:
    if _checkpoint_store is None:
        raise RuntimeError(
            "AM checkpoint store not initialized — run inside a Celery worker process."
        )
    return _checkpoint_store


def get_am_config() -> AMConfig:
    if _am_config is None:
        raise RuntimeError("AM config not initialized — run inside a Celery worker process.")
    return _am_config


def get_lg_checkpointer() -> MongoDBSaver:
    """The deep engine's LangGraph checkpointer — durable turn/interrupt state
    for ``DeepAgentEngine`` runs, separate from AM's own thread/transcript
    Mongo collections (which stay the UI source of truth either way)."""
    if _lg_checkpointer is None:
        raise RuntimeError(
            "LangGraph checkpointer not initialized — run inside a Celery worker process."
        )
    return _lg_checkpointer


@signals.worker_process_init.connect
def init_worker(**_kwargs):
    global _worker_loop, _api_client, _thread_manager, _checkpoint_store, _am_config
    global _lg_mongo_client, _lg_checkpointer
    config = Config()
    initialize_logger(config)
    _worker_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_worker_loop)

    _am_config = AMConfig()
    _api_client = APIClient(base_url=_am_config.api_client_base_url)
    mongo = _worker_loop.run_until_complete(create_mongo_client(_am_config.mongo_uri))
    db = mongo.get_db(_am_config.db_name)
    _thread_manager = ThreadProxy(_am_config, _api_client)
    _checkpoint_store = CheckpointRepository(db=db)

    # MongoDBSaver takes a *synchronous* PyMongo client (its aget/aput methods
    # run the sync driver in a thread executor internally) — deliberately a
    # separate client from the async one AM uses everywhere else.
    _lg_mongo_client = MongoClient(_am_config.mongo_uri)
    _lg_checkpointer = MongoDBSaver(
        client=_lg_mongo_client,
        db_name=_am_config.db_name,
        checkpoint_collection_name=_am_config.lg_checkpoint_collection,
        writes_collection_name=_am_config.lg_checkpoint_writes_collection,
    )


@signals.worker_process_shutdown.connect
def shutdown_worker(**_kwargs):
    global _worker_loop, _api_client, _thread_manager, _checkpoint_store, _am_config
    global _lg_mongo_client, _lg_checkpointer
    if _worker_loop is not None:
        if _api_client is not None:
            _worker_loop.run_until_complete(_api_client.close())
        if _thread_manager is not None:
            _worker_loop.run_until_complete(_thread_manager.close())
        _worker_loop.close()
    if _lg_mongo_client is not None:
        _lg_mongo_client.close()
    _worker_loop = None
    _api_client = None
    _thread_manager = None
    _checkpoint_store = None
    _am_config = None
    _lg_mongo_client = None
    _lg_checkpointer = None
