# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from bson import ObjectId

from src.common.context_vars.session_context import (
    get_action_context,
    session_id_context,
)
from src.common.exceptions import (
    ActionTimeoutError,
    AuthorizationError,
    UnprocessableEntityError,
)
from src.common.logger.logger import LoggerManager
from src.common.logger import logger as logger_module
from src.core.task.action import job_copies, sync_action_service
from src.core.task.action.job_copies import JobCopies
from src.core.task.action.sync_action_service import SyncActionRequest, SyncActionService
from tests.unit.task.test_job_copies import FakeCollection

ACTION, CONNECTION, TASK = (str(ObjectId()) for _ in range(3))


class Task(SimpleNamespace):
    def model_dump(self, mode=None):
        return {"name": self.name, "parent_laui": ObjectId(CONNECTION)}


@pytest.fixture
def items():
    return {
        ACTION: SimpleNamespace(
            item_type="action",
            name="Echo",
            sync=True,
            codeblock={"main.py": "def run(obj, **kwargs):\n    return {'obj': obj, **kwargs}"},
        ),
        CONNECTION: SimpleNamespace(
            item_type="connection.git", name="github", content={"git_token": "t"}
        ),
        TASK: Task(item_type="task", name="orders"),
    }


@pytest.fixture
def logs(tmp_path, monkeypatch):
    manager = LoggerManager(SimpleNamespace(logs_dir=tmp_path / "logs"))
    monkeypatch.setattr(logger_module, "_global_logger_manager", manager)
    return tmp_path / "logs"


@pytest.fixture
def service(items, tmp_path, monkeypatch, logs):
    monkeypatch.setattr(sync_action_service, "get_user_laui", lambda: "viewer")
    monkeypatch.setattr(sync_action_service, "get_current_token", lambda: "viewer-token")
    catalog = SimpleNamespace(
        find_item=AsyncMock(side_effect=lambda item_laui, include_deleted: items[str(item_laui)])
    )
    access = SimpleNamespace(check_item_view_access=AsyncMock())
    return SyncActionService(catalog, access, timeout=5, action_dir=tmp_path)


@pytest.mark.asyncio
async def test_returns_the_result_and_runs_as_the_viewer(service, tmp_path):
    result = await service.run(
        SyncActionRequest(
            item_laui=ACTION,
            connection_laui=CONNECTION,
            task_laui=TASK,
            action_variables={"limit": 3},
        )
    )
    assert result["limit"] == 3
    assert result["obj"]["user_access_token"] == "viewer-token"
    assert result["obj"]["connection"] == {"git_token": "t"}
    assert result["obj"]["task"] == {"name": "orders", "parent_laui": CONNECTION, "laui": TASK}
    checked = [call.args for call in service.access_reader.check_item_view_access.await_args_list]
    assert checked == [(ACTION, "viewer"), (CONNECTION, "viewer"), (TASK, "viewer")]
    assert not list(tmp_path.glob("*.py"))


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, None])
async def test_only_marked_actions_run(service, items, sync):
    items[ACTION].sync = sync
    with pytest.raises(UnprocessableEntityError, match="cannot run directly"):
        await service.run(SyncActionRequest(item_laui=ACTION))


@pytest.mark.asyncio
@pytest.mark.parametrize("denied", [ACTION, CONNECTION, TASK])
async def test_every_item_needs_view_access(service, denied):
    async def check(laui, _):
        if laui == denied:
            raise AuthorizationError(message="Access denied")

    service.access_reader.check_item_view_access = check
    with pytest.raises(AuthorizationError):
        await service.run(
            SyncActionRequest(item_laui=ACTION, connection_laui=CONNECTION, task_laui=TASK)
        )


@pytest.mark.asyncio
async def test_items_must_have_the_right_type(service):
    with pytest.raises(UnprocessableEntityError):
        await service.run(SyncActionRequest(item_laui=TASK))
    with pytest.raises(UnprocessableEntityError):
        await service.run(SyncActionRequest(item_laui=ACTION, connection_laui=TASK))


@pytest.mark.asyncio
async def test_slow_action_times_out(service, items):
    items[ACTION].codeblock = {"main.py": "import time\ndef run(obj):\n    time.sleep(1)"}
    service.timeout = 0.1
    started = time.monotonic()
    with pytest.raises(ActionTimeoutError):
        await service.run(SyncActionRequest(item_laui=ACTION))
    assert time.monotonic() - started < 0.9


@pytest.mark.asyncio
async def test_error_in_the_action_is_reported(service, items):
    items[ACTION].codeblock = {"main.py": "def run(obj):\n    raise ValueError('no such table')"}
    with pytest.raises(UnprocessableEntityError) as error:
        await service.run(SyncActionRequest(item_laui=ACTION))
    assert error.value.message == "no such table"


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_the_log_is_where_the_log_viewer_looks(service, items, logs, fails):
    line = "raise ValueError('no such table')" if fails else "return True"
    code = "from src.common.logger.logger import log_info\n"
    code += f"def run(obj):\n    log_info('action', 'run', 's', 'my line')\n    {line}"
    items[ACTION].codeblock = {"main.py": code}
    token = session_id_context.set("the-session")
    try:
        await service.run(SyncActionRequest(item_laui=ACTION))
    except UnprocessableEntityError:
        assert fails
    finally:
        session_id_context.reset(token)
    [file] = logs.rglob("Echo.log")
    folder = "task_laui=no-task-laui/session_id=the-session/category=ACTION/Echo.log"
    assert str(file).endswith(folder)
    text = file.read_text()
    assert "my line" in text
    assert ("no such table" in text, "Finished in" in text) == (fails, not fails)
    assert get_action_context() == {}


@pytest.mark.asyncio
async def test_a_promised_format_is_enforced(service, items):
    items[ACTION].output_format = "run_status"
    with pytest.raises(UnprocessableEntityError, match="did not return the run_status format"):
        await service.run(SyncActionRequest(item_laui=ACTION))
    items[ACTION].codeblock = {"main.py": "def run(obj):\n    return {'runs': []}"}
    assert (await service.run(SyncActionRequest(item_laui=ACTION)))["schedule"] is None


DETAILS = """def run(obj, run_id, limit, page_token=None, **kwargs):
    if run_id == "bad":
        return {"items": "none"}
    return {"state": "succeeded", "items": [{"name": run_id, "state": "succeeded"}]}
"""


@pytest.mark.asyncio
async def test_jobs_of_a_run_come_from_a_copy_for_everybody_with_the_connection(
    service, items, monkeypatch
):
    monkeypatch.setattr(job_copies, "log_error", lambda *_: None)
    items[ACTION].codeblock = {"main.py": DETAILS}
    items[ACTION].output_format = "run_details"
    service.job_copies = JobCopies({"run_job_copies": FakeCollection()})
    keys = []
    read = service.job_copies.read
    service.job_copies.read = lambda key, *args: keys.append(key) or read(key, *args)

    async def ask(user, connection, run_id="r1"):
        monkeypatch.setattr(sync_action_service, "get_user_laui", lambda: user)
        return await service.run(
            SyncActionRequest(
                item_laui=ACTION, connection_laui=connection, action_variables={"run_id": run_id}
            )
        )

    found = await ask("ann", CONNECTION)
    assert [job["name"] for job in found["items"]] == ["r1"]
    await ask("bob", CONNECTION)
    assert len(set(keys)) == 1
    # Without a connection the answer can depend on what a person may view.
    await ask("ann", None)
    await ask("bob", None)
    assert len(set(keys)) == 3
    assert "did not return the run_details format" in (await ask("ann", None, "bad"))["error"]
    with pytest.raises(UnprocessableEntityError, match="run_id"):
        await ask("ann", None, "")


@pytest.mark.asyncio
async def test_the_copy_is_not_shown_without_access(service, items):
    items[ACTION].output_format = "run_details"
    service.access_reader.check_item_view_access = AsyncMock(
        side_effect=AuthorizationError(message="Access denied")
    )
    with pytest.raises(AuthorizationError):
        await service.run(SyncActionRequest(item_laui=ACTION, action_variables={"run_id": "1"}))
