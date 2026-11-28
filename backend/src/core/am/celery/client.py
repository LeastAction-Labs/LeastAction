# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Dispatch helper used by the API process to enqueue AM work.

Imports AM's own Celery app and sends to the ``la_agents`` queue. Importing the
AM app here is safe in the web process: the worker signal handlers only fire
inside a worker, and the task getters raise only when called.
"""

from typing import Any

from src.core.am.celery.app import am_cfg, app


def dispatch_agent_run(ctx_dict: dict[str, Any]) -> str:
    """Enqueue ``am.execute_agent_task`` and return the Celery task id."""
    result = app.send_task(
        "am.execute_agent_task",
        args=[ctx_dict],
        queue=am_cfg.agent_queue,
    )
    return result.id


def dispatch_agent_action(ctx_dict: dict[str, Any]) -> str:
    """Enqueue ``am.execute_agent_action`` (deterministic replay of an approved,
    previously-queued external action) and return the Celery task id."""
    result = app.send_task(
        "am.execute_agent_action",
        args=[ctx_dict],
        queue=am_cfg.agent_queue,
    )
    return result.id
