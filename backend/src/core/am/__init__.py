# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""
LeastAction Agent Manager (AM).

AM is an isolated product package. The dependency direction is strictly
**AM -> MW (core)**, never the reverse:

  * AM imports core (config, celery config, db, secrets, session service) freely.
  * MW (`src.core.*`) does NOT import `src.core.am.*`, with a single exception: one
    optional, guarded `include_router` hook in `src.core.api.router` that
    no-ops if this package is absent.

AM runs on its own Celery app (`src.core.am.celery.app`, queue `la_agents`) sharing
the same Redis broker and Mongo database as core, so the two interoperate
without coupling. See `agent_design.md` Phase 0.5.
"""
