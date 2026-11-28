# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM wire + persistence models."""

from typing import Any

from pydantic import BaseModel, ConfigDict

from src.core.am.transcript.schema import Role


class Turn(BaseModel):
    content: str
    meta: dict[str, Any] | None = None
    role: Role
