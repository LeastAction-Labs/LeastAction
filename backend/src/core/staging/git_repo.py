# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Reads commits and files from a Git repository without checking it out."""

import base64
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Any

ALLOWED_PROTOCOLS = ("https", "http", "git")
_FIELD = "\x1f"
_RECORD = "\x1e"
_BRANCH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./\-]*$")


class GitError(Exception):
    pass


@dataclass
class Commit:
    sha: str
    parents: list[str]
    author: str
    date: str
    subject: str
    branches: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "sha": self.sha,
            "parents": self.parents,
            "author": self.author,
            "date": self.date,
            "subject": self.subject,
            "branches": self.branches,
        }


def check_repo_url(url: str) -> str:
    scheme = url.split("://", 1)[0] if "://" in url else ""
    if scheme not in ALLOWED_PROTOCOLS:
        raise GitError(f"The repository URL must start with {', '.join(ALLOWED_PROTOCOLS)}://")
    if "@" in url.split("://", 1)[1].split("/", 1)[0]:
        raise GitError("Put the user name and token in the connection, not in the repository URL")
    return url


class GitRepo:
    """A temporary bare copy that holds the latest commits of the given branches.

    File contents are only downloaded when they are read.
    """

    def __init__(
        self,
        url: str,
        branches: list[str],
        connection: dict[str, Any] | None = None,
        depth: int = 200,
        with_files: bool = False,
        timeout: int = 15,
    ):
        self.url = check_repo_url(url)
        self.branches = list(dict.fromkeys(branches))
        for branch in self.branches:
            if not _BRANCH.match(branch) or ".." in branch:
                raise GitError(f"'{branch}' is not a valid branch name")
        self.depth = depth
        self.with_files = with_files
        self.timeout = timeout
        self.path = ""
        self.env = self._environment(connection or {})

    def _environment(self, connection: dict[str, Any]) -> dict[str, str]:
        env = {
            "PATH": os.getenv("PATH", "/usr/bin:/bin"),
            "HOME": tempfile.gettempdir(),
            "LC_ALL": "C.UTF-8",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ALLOW_PROTOCOL": ":".join(ALLOWED_PROTOCOLS),
        }
        token = connection.get("git_token")
        if token and self.url.startswith("http"):
            user = connection.get("git_username") or "x-access-token"
            login = base64.b64encode(f"{user}:{token}".encode()).decode()
            # Through the environment, so the token is in no command line or error message,
            # and only for this repository's address.
            env["GIT_CONFIG_COUNT"] = "1"
            env["GIT_CONFIG_KEY_0"] = f"http.{self.url}.extraHeader"
            env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {login}"
        return env

    def __enter__(self) -> "GitRepo":
        self.path = tempfile.mkdtemp(prefix="la_staging_git_")
        try:
            self._git("init", "--bare", "--quiet", ".")
            self._git("remote", "add", "origin", self.url)
            if self.with_files:
                # Lets git download a file's content when it is first read.
                self._git("config", "remote.origin.promisor", "true")
                self._git("config", "remote.origin.partialclonefilter", "blob:none")
            self._git(
                "fetch",
                "--quiet",
                "--no-tags",
                f"--depth={self.depth}",
                f"--filter={'blob:none' if self.with_files else 'tree:0'}",
                "origin",
                *[f"+refs/heads/{b}:refs/remotes/origin/{b}" for b in self.branches],
            )
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        if self.path:
            shutil.rmtree(self.path, ignore_errors=True)
            self.path = ""

    def _git(self, *args: str, stdin: str | None = None) -> str:
        try:
            done = subprocess.run(
                ["git", *args],
                cwd=self.path,
                env=self.env,
                capture_output=True,
                input=stdin.encode() if stdin is not None else None,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            raise GitError(f"Git did not answer within {self.timeout} seconds") from e
        if done.returncode != 0:
            raise GitError(_explain(done.stderr.decode("utf-8", "replace")))
        return done.stdout.decode("utf-8", "replace")

    def head(self, branch: str) -> str:
        return self._git("rev-parse", f"refs/remotes/origin/{branch}").strip()

    def commits(self, branch: str, limit: int | None = None) -> list[Commit]:
        """Newest first; a commit always comes before its parents."""
        out = self._git(
            "log",
            "--topo-order",
            f"--max-count={limit or self.depth}",
            f"--format=%H{_FIELD}%P{_FIELD}%an{_FIELD}%cI{_FIELD}%s{_RECORD}",
            f"refs/remotes/origin/{branch}",
        )
        commits = []
        for record in out.split(_RECORD):
            if record.strip():
                sha, parents, author, date, subject = record.strip("\n").split(_FIELD, 4)
                commits.append(Commit(sha, parents.split(), author, date, subject, [branch]))
        return commits

    def files(self, branch: str, folder: str) -> dict[str, str]:
        """{path: content id} for every regular file under the folder."""
        folder = folder.strip("/")
        if folder.startswith(":") or ".." in folder.split("/"):
            raise GitError(f"'{folder}' is not a valid folder")
        args = ["ls-tree", "-r", "-z", f"refs/remotes/origin/{branch}"]
        if folder and folder != ".":
            args += ["--", f"{folder}/"]
        files = {}
        for entry in self._git(*args).split("\0"):
            if entry:
                info, path = entry.split("\t", 1)
                mode, _, blob = info.split()
                if mode.startswith("100"):
                    files[path] = blob
        return files

    def download(self, blobs: list[str]) -> None:
        """Gets many files at once. Without it, git asks the server for each one it reads."""
        if len(blobs) < 2:
            return
        try:
            self._git(
                "-c",
                "fetch.negotiationAlgorithm=noop",
                "fetch",
                "--quiet",
                "--no-tags",
                "--no-write-fetch-head",
                "--filter=blob:none",
                "--stdin",
                "origin",
                stdin="\n".join(dict.fromkeys(blobs)),
            )
        except GitError:
            pass  # An old server may refuse this; read() then gets them one by one.

    def read(self, blob: str) -> str:
        return self._git("cat-file", "blob", blob)


def _explain(stderr: str) -> str:
    text = stderr.strip()
    low = text.lower()
    if "authentication failed" in low or "could not read username" in low or "403" in low:
        return "Git refused the login. Check the Git connection's user name and token."
    if "couldn't find remote ref" in low:
        return "The branch does not exist in the repository."
    if "not found" in low:
        return "Repository not found, or the Git connection may not read it."
    if "could not resolve host" in low or "unable to access" in low or "unable to connect" in low:
        return "Could not reach the Git server."
    return text.splitlines()[-1][:300] if text else "Git failed without a message"


def read_history(
    repo: GitRepo, beta: str | None, prod: str | None, limit: int = 200
) -> dict[str, Any]:
    """Commits of both branches, each once, with the branches they are on.

    `beta` lists the newest beta commits. `prod_only` lists the prod commits that were not
    merged from beta: a normal merge commit is left out, because its beta commits already
    have a row. `graph` holds the parents of every loaded commit, to tell whether one
    commit includes another.
    """
    beta_commits = repo.commits(beta) if beta else []
    prod_commits = repo.commits(prod) if prod else []
    beta_shas = {c.sha for c in beta_commits}
    prod_shas = {c.sha for c in prod_commits}
    for commit in beta_commits:
        commit.branches = ["beta"] + (["prod"] if commit.sha in prod_shas else [])
    prod_only = []
    for commit in prod_commits:
        if commit.sha in beta_shas:
            continue
        commit.branches = ["prod"]
        merges_beta = any(parent in beta_shas for parent in commit.parents[1:])
        if not merges_beta:
            prod_only.append(commit)
    return {
        "beta": [c.as_dict() for c in beta_commits[:limit]],
        "prod_only": [c.as_dict() for c in prod_only[:limit]],
        "graph": {c.sha: c.parents for c in [*beta_commits, *prod_commits]},
    }
