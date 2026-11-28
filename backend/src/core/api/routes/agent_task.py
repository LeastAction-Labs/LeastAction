# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import traceback

from fastapi import APIRouter, Depends, HTTPException
from src.core.am.api_request import CreateAgentTaskRequest, RunAgentTaskRequest, RunAgentTaskResponse
from src.core.am.service import AgentManager, get_agent_manager
from src.common.exceptions import LAException
from src.common.logger.logger import log_error
from src.core.api.utils import convert_objectid_to_str

agent_task_router = APIRouter()


@agent_task_router.post("/agent_task")
async def create_agent_task(
    request: CreateAgentTaskRequest,
    agent_manager: AgentManager = Depends(get_agent_manager),
):
    """Create an agent in a team (Agent Explorer "Create agent")."""
    try:
        return await agent_manager.create_agent_task(request)
    except LAException as e:
        log_error("API", "agent_task_router", "create", f"{e.message}\n{traceback.format_exc()}")
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )


@agent_task_router.post("/agent_task/run", response_model=RunAgentTaskResponse)
async def run_agent_task(
    request: RunAgentTaskRequest,
    agent_manager: AgentManager = Depends(get_agent_manager),
):
    """Start a new thread (or resume an existing one) and enqueue one turn."""
    try:
        return convert_objectid_to_str((await agent_manager.run_agent_task(request)).model_dump())
    except LAException as e:
        log_error(
            "API", "agent_task_router", "run", f"{e.message}\n{traceback.format_exc()}"
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error("API", "agent_task_router", "run", f"{e}\n{traceback.format_exc()}")
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": str(e)}
        )
