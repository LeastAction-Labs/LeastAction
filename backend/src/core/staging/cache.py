# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Answers that several requests or tasks can share for a short time."""

import hashlib
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from src.core.staging.catalog import CatalogError


def cached(key: str, read, seconds: float = 60) -> Any:
    """What read() returned at most `seconds` ago, also when it was an error.

    Everybody on this machine who asks at the same moment shares one call, so 0 seconds means a
    new answer without asking twice. The key must name the person if the answer depends on them.
    """
    import fcntl

    asked = time.time()
    folder = Path(tempfile.gettempdir()) / "leastaction_staging"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = None
        if not saved or saved["at"] < asked - seconds:
            saved = {}
            try:
                saved["answer"] = read()
            except CatalogError as e:
                saved["error"] = str(e)
            saved["at"] = time.time()
            path.write_text(json.dumps(saved), encoding="utf-8")
    if saved.get("error"):
        raise CatalogError(saved["error"])
    return saved["answer"]
