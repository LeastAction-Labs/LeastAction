# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
operator_type = "leastaction"

bashblock = {"script.sh": ""}

codeblock = {
    "main.py": """
import json

from src.common.logger.logger import log_info
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.monitor import MonitorError, run_monitor


def initialize(task):
    return {}


def run(task, conn):
    payload = task.get("payload") or {}
    if isinstance(payload, str):
        payload = json.loads(payload)
    try:
        result = run_monitor(
            CatalogClient(task.get("user_access_token")),
            payload["project_laui"],
            payload["stage"],
            task=task,
            log=lambda message: log_info("task", "monitor", "sync", message),
        )
    except (CatalogError, MonitorError) as e:
        # "error" is retried after 5 minutes; "fail" would stop the schedule.
        return {"execution_type": "sync", "status": "error", "error": str(e)}
    return {"execution_type": "sync", "status": "success", "result": result}


def check_completion(task, conn, run_details):
    return {"status": (run_details or {}).get("status", "error")}


def finish(task, conn, completion, run_details):
    return None
"""
}

connection = {"git_username": "", "git_token": ""}

payload = '{"project_laui": "", "stage": "beta"}'

prompt = "Watches a Git branch and keeps a stage's validation tasks the same as the files on it."

install_docs = """# LeastActionGitMonitor — Install Guide

No extra packages. The Start button on a project's Git tab creates the task for you.
"""

guide_docs = """# LeastActionGitMonitor — Operator Guide

Watches a Git branch and keeps a stage's validation tasks the same as the files on it.

Every 5 minutes it reads the latest commit and, for each changed file in the stage's folder,
creates or updates one task:

- A file uses the same header as LeastActionGitToTask, plus an optional `stages` list.
- `connection_name` may be an alias that the stage's settings map to a real connection.
- A task that is running is updated on the next check.
- A deleted file is reported on the Git tab. Its task is kept.

## Payload

    {"project_laui": "...", "stage": "beta"}

See the documentation: CI/CD, Project staging page.
"""

description = "Watches a Git branch and keeps a stage's validation tasks the same as the files on it."

publisher = "LeastAction"

metadata = {
    "service": "Git",
    "category": "Staging",
    "tags": ["staging", "git", "monitor"],
}

version_details = {"version": "0.0.0", "core": ["0.*"]}
