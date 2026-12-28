# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Commits of both branches, read from Git."""

from typing import Any

from src.core.staging.cache import cached
from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.git_repo import GitError, GitRepo, read_history
from src.core.staging.stage import STAGES, load_connection, load_project, load_stage

MAX_COMMITS = 200


def git_status(
    catalog: CatalogClient, project_laui: str, user: str, limit: int = 20, fresh: bool = False
) -> dict[str, Any]:
    """The newest commits. `more` tells whether a larger limit would return more."""
    limit = max(1, min(limit, MAX_COMMITS))
    history = git_history(catalog, load_project(catalog, project_laui), user, fresh)
    found = {name: history[name][:limit] for name in ("beta", "prod_only")}
    more = limit < MAX_COMMITS and any(len(history[name]) > limit for name in found)
    return {**found, "branches": history["branches"], "error": history["error"], "more": more}


def git_history(
    catalog: CatalogClient, project: dict[str, Any], user: str, fresh: bool = False
) -> dict[str, Any]:
    """Every loaded commit and its parents. Problems are returned as `error`.

    The page's requests share one answer: they are sent together and must fit each other.
    """
    stages = [load_stage(catalog, project, name) for name in STAGES]
    ready = {s.names.stage: s for s in stages if s.git.get("repo_url") and s.git.get("branch")}
    branches = {name: stage.git["branch"] for name, stage in ready.items()}
    empty = {"branches": branches, "beta": [], "prod_only": [], "graph": {}, "error": None}
    if not ready:
        return empty
    if len({stage.git["repo_url"] for stage in ready.values()}) > 1:
        return {**empty, "error": "Beta and prod must use the same repository"}
    source = next(iter(ready.values()))

    def read() -> dict[str, Any]:
        try:
            with GitRepo(
                source.git["repo_url"],
                list(branches.values()),
                connection=load_connection(catalog, source, source.git.get("connection", "")),
            ) as repo:
                return {**empty, **read_history(repo, branches.get("beta"), branches.get("prod"))}
        except (GitError, CatalogError) as e:
            return {**empty, "error": str(e)}

    settings = [stage.git for stage in ready.values()]
    return cached(f"git/{user}/{project['laui']}/{settings}", read, 0 if fresh else 20)
