# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.core.dataplane.executors import _BQ_SYNONYMS
from src.core.validation.service import CodeblockValidator

ROOT = Path(__file__).parents[3] / "onboarding_setup"
ACTIONS = [
    "LeastActionLabs/LeastActionGitStatus",
    "LeastActionLabs/LeastActionGitValidationStatus",
    "LeastActionLabs/LeastActionGitValidationDetails",
    "LeastActionLabs/LeastActionWorkflowRunStatus",
    "LeastActionLabs/LeastActionWorkflowRunDetails",
    "LeastActionLabs/LeastActionGitStagingStart",
    "LeastActionLabs/LeastActionCheckRunStep",
    "Google/GCPDataformRunStatus",
    "Google/GCPDataformRunDetails",
]


@pytest.mark.parametrize("name", ACTIONS)
def test_actions_are_valid_and_marked_sync(name):
    module = runpy.run_path(str(ROOT / "actions" / f"{name}.py"))
    result = CodeblockValidator().validate(
        module["codeblock"], "action", bashblock=module["bashblock"], sync=module["sync"]
    )
    assert result.valid, result.errors
    assert module["sync"] is True


def test_only_sync_actions_may_return_data():
    code = {"main.py": "def run(obj):\n    return {'rows': 1}\n"}
    assert not CodeblockValidator().validate(code, "action").valid
    assert CodeblockValidator().validate(code, "action", sync=True).valid


@pytest.mark.parametrize(
    "path",
    [
        "LeastActionLabs/LeastActionGitMonitor.py",
        "Google/GCPBigQueryValidatorSQL.py",
        "Postgresql/PostgresqlValidatorSQL.py",
        "DBT/DBTRunModel.py",
    ],
)
def test_operators_are_valid(path):
    module = runpy.run_path(str(ROOT / "operators" / path))
    result = CodeblockValidator().validate(
        module["codeblock"], "operator", bashblock=module["bashblock"]
    )
    assert result.valid, result.errors


class Rows(list):
    @property
    def total_rows(self):
        return len(self)


class FakeBigQuery:
    def query(self, sql, job_config=None):
        if sql == "bad":
            raise RuntimeError("Syntax error")
        return SimpleNamespace(result=lambda: Rows(sql))


def bigquery_operator():
    module = runpy.run_path(str(ROOT / "operators/Google/GCPBigQueryValidatorSQL.py"))
    code = {}
    exec(module["codeblock"]["main.py"], code)
    return code


def run_checks(queries):
    task = {"name": "orders", "payload": {"queries": queries}, "connection": {}}
    return bigquery_operator()["run"](task, FakeBigQuery())


@pytest.mark.parametrize("name", [*_BQ_SYNONYMS["credentials"], "service_account_json"])
def test_bigquery_reads_the_key_names_of_inspect_data(name, monkeypatch):
    code = bigquery_operator()
    monkeypatch.setattr(code["bigquery"], "Client", lambda **options: options)
    monkeypatch.setattr(
        code["service_account"].Credentials, "from_service_account_info", lambda info: info
    )
    key = '{"project_id": "from-key"}'
    options = code["initialize"]({"connection": {name: key, "region": "EU"}})
    assert options["credentials"] == {"project_id": "from-key"}
    assert (options["project"], options["location"]) == ("from-key", "EU")


def test_bigquery_without_a_key_uses_the_default_login(monkeypatch):
    code = bigquery_operator()
    monkeypatch.setattr(code["bigquery"], "Client", lambda **options: options)
    options = code["initialize"]({"connection": {"credentials_json": "", "project_id": "p"}})
    assert options == {"project": "p", "location": None}


def test_bigquery_output_when_all_checks_pass():
    output = run_checks([{"name": "Rows", "sql": [{"n": 3}], "pass_condition": "n > 0 and n < 9"}])
    assert (output["status"], output["execution_type"]) == ("success", "sync")
    assert output["result"]["message"] == "1 of 1 checks passed"


def test_only_critical_checks_fail_the_task():
    warning = {"name": "W", "sql": [{"n": 1}], "pass_condition": "n == 0", "severity": "warning"}
    output = run_checks([warning])
    assert output["status"] == "success"
    assert output["result"]["checks"][0]["status"] == "warning"
    output = run_checks([warning, {"name": "C", "sql": [{"n": 1}], "pass_condition": "n == 0"}])
    assert output["status"] == "failed"
    assert output["error"] == "1 of 2 checks failed: C"


@pytest.mark.parametrize(
    "query",
    [
        {"sql": "bad", "pass_condition": "n > 0"},
        {"sql": [{"n": None}], "pass_condition": "n < 5"},
        {"sql": [{"n": 1}], "pass_condition": "missing > 0"},
        {"sql": [{"n": 1}], "pass_condition": "print(n)"},
        {"sql": []},
    ],
)
def test_a_check_that_gives_no_answer_does_not_pass(query):
    assert run_checks([query])["status"] == "failed"


def test_report_escapes_values():
    code = bigquery_operator()
    check = {"name": "<b>", "status": "failed", "value": "<script>", "expected": "a < b"}
    from datetime import UTC, datetime

    html = code["render"]("T", "m", [check], datetime.now(UTC))
    assert "<script>" not in html
    assert "&lt;b&gt;" in html


def test_postgresql_check_format():
    module = runpy.run_path(str(ROOT / "operators/Postgresql/PostgresqlValidatorSQL.py"))
    source = module["codeblock"]["main.py"]
    start = source.index("def to_check")
    code = {}
    exec(source[start : source.index("def send_report_to_catalog")], code)
    result = {"name": "Nulls", "severity": "warning", "passed": False, "value": "n = 2"}
    assert code["to_check"]({**result, "expected": "n == 0"}) == {
        "name": "Nulls",
        "status": "warning",
        "value": "n = 2",
        "expected": "n == 0",
    }
    assert code["to_check"]({**result, "severity": "critical"})["status"] == "failed"
