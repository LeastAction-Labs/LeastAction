# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM's own Celery app.

A SEPARATE Celery application from ``src.core.celery.app`` that shares the same
Redis broker. This is the mechanism that keeps the dependency one-directional:
core's app never imports AM, and the AM worker runs:

    celery -A src.core.am.celery.app worker -Q la_agents

Task names are namespaced (``am.*``) so they cannot collide with core's
``least_action.*`` tasks on the shared broker.
"""

from celery import Celery

from src.core.am.config import AMConfig

am_cfg = AMConfig()


def get_am_config() -> AMConfig:
    return am_cfg


app = Celery(
    "least_action_am",
    broker=am_cfg.broker_url,
    backend=am_cfg.result_backend,
)

_worker = am_cfg.worker_config
app.conf.update(
    task_default_queue=am_cfg.agent_queue,
    worker_prefetch_multiplier=_worker.get("prefetch_multiplier", 1),
    task_acks_late=_worker.get("acks_late", True),
    task_track_started=_worker.get("track_started", True),
    task_reject_on_worker_lost=_worker.get("reject_on_worker_lost", True),
    worker_max_tasks_per_child=_worker.get("max_tasks_per_child", 100),
    worker_send_task_events=_worker.get("send_task_events", True),
    task_send_sent_event=_worker.get("send_sent_event", True),
)

# Register worker signal handlers (per-worker event loop + Mongo client).
import src.core.am.celery.worker_init  # noqa: E402,F401

# Register task definitions.
import src.core.am.celery.tasks.registry  # noqa: E402,F401
