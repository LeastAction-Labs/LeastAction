# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import asyncio
import os
import time
from contextlib import asynccontextmanager

from aioredlock import Aioredlock, LockError
from bson import ObjectId
from pydantic_mongo import PydanticObjectId

from src.common.exceptions import ResourceLockedError
from src.common.utils import load_system_config

cfg = load_system_config()
redis_url = cfg["celery"]["broker_url"]
redis_host = os.getenv("REDIS_HOST")
if redis_host:
    redis_url = redis_url.replace("localhost", redis_host)

pk_lock_manager = Aioredlock([redis_url])
laui_lock_manager = Aioredlock([redis_url])


@asynccontextmanager
async def lock_multiple_docs(doc_ids: list[str | PydanticObjectId | ObjectId]):

    processed_doc_ids = [str(doc_id) for doc_id in doc_ids]
    sorted_ids = sorted(set(processed_doc_ids))
    lock_keys = [f"lock:{sorted_id}" for sorted_id in sorted_ids]

    # We will store all acquired locks in a list to release them later
    acquired_locks = []

    try:
        for key in lock_keys:
            # We acquire locks one by one in the sorted order
            lock = await laui_lock_manager.lock(key, lock_timeout=30)
            acquired_locks.append(lock)

        yield

    finally:
        # 3. Release all acquired locks in REVERSE order
        # (Releasing in reverse is standard practice, though less critical than acquisition order)
        for lock in reversed(acquired_locks):
            try:
                await laui_lock_manager.unlock(lock)
            except Exception:
                # We catch exceptions during unlock so one failure doesn't
                # prevent other locks from being released.
                pass


@asynccontextmanager
async def wait_for_lock(key: str, wait_seconds: float = 120.0, lock_timeout: int = 60):
    """Hold ``key`` for the block, WAITING for it rather than failing fast.

    ``lock_pk``/``lock_multiple_docs`` inherit aioredlock's default three retries
    (~1 second) and then raise, which suits a user-facing request that can be told
    to try again. It does not suit a writer that must not lose its work: several
    agents marking one document take turns for as long as it takes, and a lost
    acquisition there means a batch of fields is silently dropped.

    So this retries until ``wait_seconds`` is spent, and if the lock is still not
    free it yields ANYWAY — an unserialised write is a risk, a refused write is a
    certainty. The caller is expected to log that case; keep ``wait_seconds``
    comfortably under the caller's own timeout so waiting never looks like a hang.
    """
    lock = None
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while True:
        try:
            lock = await laui_lock_manager.lock(key, lock_timeout=lock_timeout)
            break
        except LockError:
            # Someone else holds it — that is the normal case worth waiting out.
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.25)
        except Exception:
            # Redis itself is unreachable. Retrying for two minutes would turn a
            # broker outage into a hung request; the caller is told it has no lock
            # and decides for itself.
            break
    try:
        yield lock is not None
    finally:
        if lock:
            try:
                await laui_lock_manager.unlock(lock)
            except Exception:
                pass


@asynccontextmanager
async def lock_pk(pk: str):
    lock_key = f"lock:pk:{pk}"
    lock = None

    try:
        try:
            lock = await pk_lock_manager.lock(lock_key, lock_timeout=30)
        except LockError:
            raise ResourceLockedError(
                detail=f"Resource '{pk}' is currently being processed. Please try again later."
            )
        yield

    finally:
        if lock:
            try:
                await pk_lock_manager.unlock(lock)
            except Exception:
                pass
