# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.catalog_context import catalog_context
from src.common.exceptions import LicenseError, NotFoundError
from src.common.utils import load_system_config
from src.core.admin.api_request import AdminCreateUserRequest, AdminLicenseUpdate, UpdateUserPayload
from src.core.catalog.api_request import (
    BaseCreateItemRequest,
    SearchItemsFilter,
    SearchItemsProjection,
    SearchRequest,
)
from src.core.catalog.config.catalog_loader import load_catalog_config
from src.core.catalog.orchestrator import ItemOrchestrator
from src.core.db.transaction import transactional
from src.core.ee.iam.user.schema import CreateUser
from src.core.ee.iam.user.service import UserService
from src.core.ee.license.schema import UpdateLicense, UserListPatch
from src.core.ee.license.service import LicenseService


class AdminService:
    def __init__(
        self,
        user_service: UserService,
        license_service: LicenseService,
        item_orchestrator: ItemOrchestrator,
    ):
        self.user_service = user_service
        self.license_service = license_service
        self.item_orchestrator = item_orchestrator

    @transactional
    async def create_user(self, request: AdminCreateUserRequest, password_pre_hashed: bool = False):
        """
        The one place a user and their licence seat are created together.

        Both halves matter: `create_user` sets `license_laui` on the user and
        `update_license` adds them to the licence's `user_list`, and the
        licence middleware checks BOTH before letting anyone past. A user
        created without this second step exists but can never sign in, so
        signup routes through here rather than calling `UserService` directly.
        """
        try:
            config = load_system_config()
            license = await self.license_service.get_vacant_license()
            create_user_response = await self.user_service.create_user(
                user=CreateUser(**request.model_dump(), license_laui=license.laui),
                # A caller who supplied a password has already chosen one, so
                # there is nothing to generate and nothing to force a change of.
                auto_generate=not request.password and not config.get("sso_enabled"),
                password_pre_hashed=password_pre_hashed,
            )
            await self.license_service.update_license(
                license=UpdateLicense(
                    laui=license.laui,
                    user_list_patch=UserListPatch(
                        add=[PydanticObjectId(create_user_response.user_laui)]
                    ),
                )
            )

            catalog_config = load_catalog_config()
            with catalog_context(config=catalog_config):
                users_folder = (
                    await self.item_orchestrator.search(
                        SearchRequest(
                            item_filter=SearchItemsFilter(
                                item_type="folder.users",
                            ),
                            projection=SearchItemsProjection(include=["account_laui"]),
                        ),
                    )
                ).items[0]
                await self.item_orchestrator.create_item(
                    BaseCreateItemRequest(
                        name=create_user_response.username,
                        parent_laui=users_folder.laui,
                        item_type="folder.user",
                        account_laui=users_folder.account_laui,
                        access_patch={
                            "add": {"owners": {f"U{create_user_response.user_laui}": ""}}
                        },
                    )
                )

            return create_user_response

        except NotFoundError:
            raise LicenseError(
                message="Maximum User Limit Reached",
                detail="There are no vacant slots remaining for new users. Please remove existing users to free up seats, or purchase additional licenses.",
            )

    @transactional
    async def update_license(self, request: AdminLicenseUpdate):
        patched_user_lauis = await self.license_service.update_license(license=request)
        if patched_user_lauis:
            await self.user_service.update_users(
                lauis=patched_user_lauis,
                payload=UpdateUserPayload(
                    license_laui=request.laui if request.user_list_patch.add else None
                ),
            )


from fastapi import Request


def get_admin_service(request: Request) -> AdminService:
    return request.app.state.admin_service
