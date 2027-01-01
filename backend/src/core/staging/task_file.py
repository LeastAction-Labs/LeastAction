# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Reads validation tasks from repository files.

Uses the header format of LeastActionGitToTask: JSON in a leading comment of a .sql, .py
or .yaml file, or in a `<file>.json.leastaction.json` companion of a .json payload.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from src.core.staging.stage import STAGES

COMMENT_EXTENSIONS = (".sql", ".py", ".yaml", ".yml")
COMPANION_SUFFIX = ".leastaction.json"


class TaskFileError(Exception):
    pass


@dataclass
class TaskFile:
    path: str
    name: str
    meta: dict[str, Any]
    payload: str
    stages: list[str] = field(default_factory=lambda: list(STAGES))


def task_files(files: dict[str, str]) -> dict[str, str]:
    """{path of the file with the header: id that changes when the task changes}."""
    found = {}
    for path, blob in files.items():
        low = path.lower()
        if low.endswith(COMMENT_EXTENSIONS):
            found[path] = blob
        elif low.endswith(COMPANION_SUFFIX):
            payload_blob = files.get(path[: -len(COMPANION_SUFFIX)], "")
            found[path] = f"{blob}:{payload_blob}"
    return found


def parse_task_file(path: str, version: str, read: Callable[[str], str]) -> TaskFile:
    if path.lower().endswith(COMPANION_SUFFIX):
        blob, payload_blob = version.split(":", 1)
        meta = _load(read(blob), path)
        payload = read(payload_blob) if payload_blob else ""
        default_name = PurePosixPath(path[: -len(COMPANION_SUFFIX)]).stem
    else:
        meta, payload = split_header(read(version), path)
        default_name = PurePosixPath(path).stem

    stages = meta.get("stages", list(STAGES))
    if isinstance(stages, str):
        stages = [stages]
    if not isinstance(stages, list) or any(stage not in STAGES for stage in stages):
        raise TaskFileError(f'"stages" may only list {" and ".join(STAGES)}')
    if not meta.get("operator_name"):
        raise TaskFileError('The header needs an "operator_name"')
    if not meta.get("connection_name"):
        raise TaskFileError('The header needs a "connection_name"')
    return TaskFile(path, str(meta.get("name") or default_name), meta, payload, stages)


def split_header(content: str, path: str) -> tuple[dict[str, Any], str]:
    text = content.lstrip("\ufeff").lstrip()
    if text.startswith("/*"):
        end = text.find("*/")
        if end == -1:
            raise TaskFileError("The /* header is not closed")
        return _load(text[2:end], path), text[end + 2 :].strip()

    docstring = re.match(r'[rR]?("""|\'\'\')', text)
    if docstring:
        start, end = docstring.end(), text.find(docstring.group(1), docstring.end())
        if end == -1:
            raise TaskFileError("The header docstring is not closed")
        return _load(text[start:end], path), text[end + 3 :].strip()

    lines = text.splitlines()
    count = 0
    while count < len(lines) and lines[count].lstrip().startswith(("#", "--")):
        count += 1
    if count:
        header = "\n".join(re.sub(r"^\s*(#|--)", "", line) for line in lines[:count])
        return _load(header, path), "\n".join(lines[count:]).strip()
    raise TaskFileError("No header: start the file with a comment that holds the task's JSON")


def _load(text: str, path: str) -> dict[str, Any]:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise TaskFileError("No JSON object in the header")
    try:
        meta = json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise TaskFileError(f"The header is not valid JSON: {e}") from e
    if not isinstance(meta, dict):
        raise TaskFileError("The header must be a JSON object")
    return meta
