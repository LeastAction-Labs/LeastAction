# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import subprocess

import pytest

from src.core.staging import git_repo
from src.core.staging.git_repo import GitError, GitRepo, check_repo_url, read_history


@pytest.fixture
def origin(tmp_path, monkeypatch):
    """A repository with a beta and a prod branch, reachable over file://."""
    monkeypatch.setattr(git_repo, "ALLOWED_PROTOCOLS", ("https", "file"))
    path = tmp_path / "origin"
    path.mkdir()

    def git(*args):
        command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(
            command, cwd=path, check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(name, content="x"):
        file = path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)
        git("add", ".")
        git("commit", "-m", f"Add {name}")
        return git("rev-parse", "HEAD")

    git("init", "-b", "beta")
    git("config", "uploadpack.allowFilter", "true")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    first = commit("validations/orders.sql", "/* {} */ select 1")
    git("branch", "prod")
    return {"url": f"file://{path}", "git": git, "commit": commit, "first": first}


def test_reads_commits_and_which_branches_have_them(origin):
    second = origin["commit"]("models/a.sql")
    with GitRepo(origin["url"], ["beta", "prod"]) as repo:
        history = read_history(repo, "beta", "prod")
    assert [c["sha"] for c in history["beta"]] == [second, origin["first"]]
    assert [c["branches"] for c in history["beta"]] == [["beta"], ["beta", "prod"]]
    assert history["prod_only"] == []
    assert history["graph"][second] == [origin["first"]]


def test_merge_commit_is_not_a_prod_only_commit(origin):
    second = origin["commit"]("models/a.sql")
    origin["git"]("checkout", "prod")
    origin["git"]("merge", "--no-ff", "-m", "Release", "beta")
    merge = origin["git"]("rev-parse", "HEAD")
    with GitRepo(origin["url"], ["beta", "prod"]) as repo:
        history = read_history(repo, "beta", "prod")
    assert history["prod_only"] == []
    assert history["beta"][0]["branches"] == ["beta", "prod"]
    assert second in history["graph"][merge]


def test_squash_merge_and_hotfix_are_prod_only(origin):
    origin["commit"]("models/a.sql")
    origin["git"]("checkout", "prod")
    origin["git"]("merge", "--squash", "beta")
    origin["git"]("commit", "-m", "Squashed release")
    squashed = origin["git"]("rev-parse", "HEAD")
    hotfix = origin["commit"]("models/fix.sql")
    with GitRepo(origin["url"], ["beta", "prod"]) as repo:
        history = read_history(repo, "beta", "prod")
    assert [c["sha"] for c in history["prod_only"]] == [hotfix, squashed]
    assert history["beta"][0]["branches"] == ["beta"]


def test_reads_files_of_a_folder_without_symlinks(origin):
    (origin_path := origin["url"].removeprefix("file://"))
    origin["git"]("checkout", "beta")
    subprocess.run(["ln", "-s", "/etc/passwd", f"{origin_path}/validations/link.sql"], check=True)
    origin["commit"]("models/a.sql")
    with GitRepo(origin["url"], ["beta"], depth=1, with_files=True) as repo:
        files = repo.files("beta", "validations")
        assert list(files) == ["validations/orders.sql"]
        assert repo.read(files["validations/orders.sql"]) == "/* {} */ select 1"
        assert "models/a.sql" in repo.files("beta", "")
        with pytest.raises(GitError):
            repo.files("beta", "../other")


def test_missing_branch_is_explained(origin):
    with pytest.raises(GitError, match="branch does not exist"):
        GitRepo(origin["url"], ["nope"]).__enter__()


@pytest.mark.parametrize(
    "url", ["file:///etc", "ext::sh -c id", "/tmp/repo", "https://user:token@github.com/a/b.git"]
)
def test_unsafe_urls_are_refused(url):
    with pytest.raises(GitError):
        check_repo_url(url)


@pytest.mark.parametrize("branch", ["--upload-pack=id", "a..b", "a b", ""])
def test_unsafe_branches_are_refused(branch):
    with pytest.raises(GitError):
        GitRepo("https://example.com/a.git", [branch])


def test_token_is_only_in_the_environment():
    repo = GitRepo(
        "https://example.com/a.git", ["beta"], {"git_username": "me", "git_token": "secret"}
    )
    assert repo.env["GIT_CONFIG_KEY_0"] == "http.https://example.com/a.git.extraHeader"
    assert "secret" not in repo.url
