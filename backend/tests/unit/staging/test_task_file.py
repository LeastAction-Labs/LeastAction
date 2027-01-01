# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import pytest

from src.core.staging.task_file import TaskFileError, parse_task_file, task_files

META = '{"operator_name": "Op", "connection_name": "warehouse"}'


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("v/orders.sql", f"/*\n{META}\n*/\nselect 1"),
        ("v/orders.sql", "-- " + META + "\nselect 1"),
        ("v/orders.py", f'"""\n{META}\n"""\nselect 1'),
        ("v/orders.yaml", f"# {META}\nselect 1"),
    ],
)
def test_header_styles(path, content):
    parsed = parse_task_file(path, "blob", lambda _: content)
    assert (parsed.name, parsed.payload, parsed.stages) == ("orders", "select 1", ["beta", "prod"])


def test_json_payload_with_companion():
    files = {"v/a.json": "p", "v/a.json.leastaction.json": "m", "v/b.json": "x", "README.md": "r"}
    found = task_files(files)
    assert found == {"v/a.json.leastaction.json": "m:p"}
    contents = {"m": META, "p": "[1]"}
    parsed = parse_task_file("v/a.json.leastaction.json", "m:p", contents.get)
    assert (parsed.name, parsed.payload) == ("a", "[1]")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("select 1", "No header"),
        ("/* {bad} */", "not valid JSON"),
        ('/* {"connection_name": "x"} */', "operator_name"),
        ('/* {"operator_name": "x"} */', "connection_name"),
        ("/* " + META[:-1] + ', "stages": ["dev"]} */', "stages"),
        ("/* " + META, "not closed"),
    ],
)
def test_bad_headers(content, message):
    with pytest.raises(TaskFileError, match=message):
        parse_task_file("v/orders.sql", "blob", lambda _: content)
