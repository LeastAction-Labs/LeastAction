# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import traceback
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.catalog_context import catalog_context
from src.common.context_vars.user_context import get_root_user_laui, get_user_laui
from src.common.exceptions import InvalidArgumentError, LAException
from src.common.logger.logger import log_debug, log_error, log_info
from src.common.utils import load_system_config
from src.core.admin.api_request import (
    AdminCreateUserRequest,
    GetSystemAttributesResponse,
    GetUsersRequest,
    UpdateUserPayload,
)
from src.core.admin.service import AdminService, get_admin_service
from src.core.catalog.api_request import (
    DeleteItemRequest,
    SearchItemsFilter,
    SearchItemsProjection,
    SearchRequest,
)
from src.core.catalog.config.catalog_loader import load_catalog_config
from src.core.catalog.item.repo import ItemRepository, get_item_repository
from src.core.catalog.orchestrator import ItemOrchestrator, get_item_orchestrator
from src.core.db.transaction import transactional
from src.core.ee.iam.user.service import UserService, get_user_service
from src.core.mcp.server import ALL_MCP_TOOLS, MCP_TOOL_GROUPS

admin_router = APIRouter()


@admin_router.get("/get/system")
def get_system_details():
    """Read-only view of system configuration.

    These attributes are sourced from config/system.yml and environment variables
    (e.g. AWS / EMAIL_OTP for totp_enabled) and cannot be changed at runtime.
    """
    try:
        log_info(
            "api",
            "admin_router",
            "get_system_details",
            f"user={get_user_laui()}",
        )
        config = load_system_config()
        return GetSystemAttributesResponse(
            sso_enabled=config.get("sso_enabled", False),
            instance_laui=get_root_user_laui(),
            totp_enabled=config.get("totp_enabled", False),
            signup_enabled=config.get("signup_enabled", False),
        )
    except LAException as e:
        log_error(
            "api_traceback",
            "admin_router",
            "get_system_details",
            f"LAException: {e.detail if e.detail else e.message}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error(
            "api_traceback",
            "admin_router",
            "get_system_details",
            f"Unexpected error: {str(e)}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": f"{str(e)}"}
        )


from src.core.api.routes.license import license_router

admin_router.include_router(license_router, prefix="/license")


@admin_router.post("/user/create")
async def admin_create_user(
    request: AdminCreateUserRequest,
    admin_service: AdminService = Depends(get_admin_service),
    item_orchestrator: ItemOrchestrator = Depends(get_item_orchestrator),
    item_repo: ItemRepository = Depends(get_item_repository),
):
    """Admin creates a user. Returns a temporary password to hand to the user."""
    try:
        log_info(
            "api",
            "admin_router",
            "admin_create_user",
            f"user={get_user_laui()} payload={request.model_dump(exclude={'password'})}",
        )
        config = load_system_config()
        if config.get("sso_enabled"):
            raise InvalidArgumentError("SSO is enabled. User creation is not allowed.")
        create_user_repsonse = await admin_service.create_user(request)
        return create_user_repsonse
    except LAException as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_create_user",
            f"LAException: {e.detail if e.detail else e.message}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_create_user",
            f"Unexpected error: {str(e)}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": f"{str(e)}"}
        )


@admin_router.get("/user/list")
async def admin_list_users(
    request: Annotated[GetUsersRequest, Query()],
    user_service: UserService = Depends(get_user_service),
):
    try:
        log_info(
            "api",
            "admin_router",
            "admin_list_users",
            f"user={get_user_laui()} payload={request.model_dump()}",
        )
        return await user_service.get_users(request)
    except LAException as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_list_users",
            f"LAException: {e.detail if e.detail else e.message}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_list_users",
            f"Unexpected error: {str(e)}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": f"{str(e)}"}
        )


@admin_router.get("/mcp-tools")
async def get_all_mcp_tools():
    """Return the canonical list of all available MCP tool names."""
    try:
        log_info("api", "admin_router", "get_all_mcp_tools", f"user={get_user_laui()} payload={{}}")
        return {"tools": ALL_MCP_TOOLS, "groups": MCP_TOOL_GROUPS}
    except LAException as e:
        log_error(
            "api_traceback",
            "admin_router",
            "get_all_mcp_tools",
            f"LAException: {e.detail if e.detail else e.message}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error(
            "api_traceback",
            "admin_router",
            "get_all_mcp_tools",
            f"Unexpected error: {str(e)}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": f"{str(e)}"}
        )


@admin_router.post("/user/update/{user_id}")
async def admin_update_user(
    user_id: PydanticObjectId,
    payload: UpdateUserPayload,
    user_service: UserService = Depends(get_user_service),
):
    """Set which MCP tools a user can access. Pass null to restore full access.
    Also accepts optional chat_agent_laui and chat_connection_laui to configure the default chat agent for business users."""
    try:
        log_info(
            "api",
            "admin_router",
            "admin_update_user",
            f"user={get_user_laui()} payload={{user_id={user_id}, {payload.model_dump()}}}",
        )

        config = load_system_config()
        if config.get("sso_enabled", False):
            log_debug(
                "api",
                "admin_router",
                "admin_update_user",
                "SSO is enabled, setting change_password to False",
            )
            payload.change_password = False

        if payload.allowed_mcp_tools is not None:
            unknown = [t for t in payload.allowed_mcp_tools if t not in ALL_MCP_TOOLS]
            if unknown:
                raise HTTPException(
                    status_code=400,
                    detail={"message": "Bad Request", "detail": f"Unknown tool names: {unknown}"},
                )
        update_user_data = await user_service.update_user(
            laui=PydanticObjectId(user_id), payload=payload
        )
        response = {"message": "User config updated"}
        if update_user_data:
            response.update(update_user_data)
        return response
    except LAException as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_update_user",
            f"user_id={user_id} LAException: {e.detail if e.detail else e.message}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_update_user",
            f"user_id={user_id} unexpected error: {str(e)}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": f"{str(e)}"}
        )


@admin_router.delete("/user/delete/{user_id}")
@transactional
async def admin_delete_user(
    user_id: PydanticObjectId,
    user_service: UserService = Depends(get_user_service),
    item_orchestrator: ItemOrchestrator = Depends(get_item_orchestrator),
):
    """Deletes the user. Owner access required."""
    try:
        log_info(
            "api",
            "admin_router",
            "admin_delete_user",
            f"user={get_user_laui()} payload={{user_id={user_id}}}",
        )

        user = await user_service.delete_user(user_id)
        catalog_config = load_catalog_config()
        with catalog_context(config=catalog_config):
            user_folder = (
                await item_orchestrator.search(
                    SearchRequest(
                        item_filter=SearchItemsFilter(name=user.username, item_type="folder.user"),
                        projection=SearchItemsProjection(include=["parent_laui"]),
                    )
                )
            ).items[0]
            await item_orchestrator.delete_item(
                DeleteItemRequest(
                    item_laui=user_folder.laui,
                    parent_laui=user_folder.parent_laui,
                    hard_delete=True,
                )
            )

        return {"message": "User deleted successfully"}
    except LAException as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_delete_user",
            f"user_id={user_id} LAException: {e.detail if e.detail else e.message}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=e.http_status_code, detail={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        log_error(
            "api_traceback",
            "admin_router",
            "admin_delete_user",
            f"user_id={user_id} unexpected error: {str(e)}\n{traceback.format_exc()}",
        )
        raise HTTPException(
            status_code=500, detail={"message": "Internal server error", "detail": f"{str(e)}"}
        )
