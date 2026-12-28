# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Commits of the beta and prod branches for the staging page."""

from typing import Any

from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.git_repo import GitError, GitRepo, read_history
from src.core.staging.stage import STAGES, load_connection, load_project, load_stage


def git_status(catalog: CatalogClient, project_laui: str, limit: int = 30) -> dict[str, Any]:
    """Commits of both branches, read from Git once. Problems are returned as `error`."""
    project = load_project(catalog, project_laui)
    stages = [load_stage(catalog, project, name) for name in STAGES]
    ready = {s.names.stage: s for s in stages if s.git.get("repo_url") and s.git.get("branch")}
    branches = {name: stage.git["branch"] for name, stage in ready.items()}
    empty = {"branches": branches, "beta": [], "prod_only": [], "graph": {}, "error": None}
    if not ready:
        return empty
    if len({stage.git["repo_url"] for stage in ready.values()}) > 1:
        return {**empty, "error": "Beta and prod must use the same repository"}
    source = next(iter(ready.values()))
    try:
        with GitRepo(
            source.git["repo_url"],
            list(branches.values()),
            connection=load_connection(catalog, source, source.git.get("connection", "")),
        ) as repo:
            history = read_history(repo, branches.get("beta"), branches.get("prod"), limit)
    except (GitError, CatalogError) as e:
        return {**empty, "error": str(e)}
    return {**empty, **history}
