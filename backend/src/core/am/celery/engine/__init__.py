# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""The deepagents-based execution engine (subagents, planning, HITL).

Selected per agent_task via ``engine == "deep"`` or a non-empty ``subagents``
config; everything else still runs on the legacy
``src.core.am.operators.chat_loop.AgentChatLoop``. See ``src.core.am.operators.dispatch``
for the routing switch.
"""
