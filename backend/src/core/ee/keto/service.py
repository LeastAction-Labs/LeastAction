# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import os
from socket import timeout

import httpx
from dotenv import load_dotenv
from fastapi import Request

from src.common.exceptions import AuthorizationError
from src.common.logger.logger import log_error
from src.core.ee.keto.schema import (
    GetRelationTuplesResponse,
    RelationTuple,
    RelationTupleParams,
    RelationTupleWithAction,
)

load_dotenv()


class KetoClient:
    def __init__(self):
        self.permission_check_url = os.getenv("KETO_READ_URL") + "/check"
        self.bacth_permission_check_url = os.getenv("KETO_READ_URL") + "/batch/check"
        self.relationships_read_url = os.getenv("KETO_READ_URL")
        self.relationships_write_url = os.getenv("KETO_WRITE_URL")
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=10.0,
                read=60.0,
                write=60.0,
                pool=10.0,
            )
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self):
        await self.client.close()

    async def get_relations(self, relation_tuple: RelationTupleParams):
        try:
            response = await self.client.get(
                url=self.relationships_read_url,
                params=relation_tuple.model_dump(
                    mode="json", exclude_none=True, by_alias=True
                ),
                follow_redirects=True,
            )
            response.raise_for_status()
            return GetRelationTuplesResponse(**response.json())
        except Exception as e:
            log_error("KETO", "keto_client", "get_relations", f"{str(e)}")
            raise

    async def check_permission(self, relation_tuple: RelationTupleParams) -> bool:
        try:
            response = await self.client.get(
                url=self.permission_check_url,
                params=relation_tuple.model_dump(
                    mode="json", exclude_none=True, by_alias=True
                ),
                follow_redirects=True,
            )
            if response.status_code == 403:
                raise AuthorizationError(message="unauthorized")
            response.raise_for_status()
        except Exception as e:
            log_error("KETO", "keto_client", "check_permission", f"{str(e)}")
            raise

    async def batch_check_permissions(
        self, relation_tuples: list[RelationTuple]
    ) -> list[bool]:
        try:
            batches = [
                relation_tuples[i : i + 10]
                for i in range(0, len(relation_tuples), 10)
            ]

            result = []

            for batch in batches:
                response = await self.client.post(
                    url=self.bacth_permission_check_url,
                    json={
                        "tuples": [
                            relation_tuple.model_dump(
                                mode="json", exclude_none=True, by_alias=True
                            )
                            for relation_tuple in batch
                        ]
                    },
                    follow_redirects=True,
                )
                response.raise_for_status()
                result.extend(
                    [res["allowed"] for res in response.json()["results"]]
                )

            return result
        except Exception as e:
            log_error(
                "KETO", "keto_client", "batch_check_permissions", f"{str(e)}"
            )
            raise

    async def create_relation(self, relation_tuple: RelationTuple):
        try:
            response = await self.client.put(
                url=self.relationships_write_url,
                json=relation_tuple.model_dump(mode="json"),
                follow_redirects=True,
            )
            response.raise_for_status()
        except Exception as e:
            log_error("KETO", "keto_client", "create_relation", f"{str(e)}")
            raise

    async def delete_relation(self, relation_tuple: RelationTupleParams):
        try:
            response = await self.client.delete(
                url=self.relationships_write_url,
                params=relation_tuple.model_dump(
                    exclude_none=True,
                    mode="json",
                    by_alias=True,
                    exclude=["page_token", "page_size"],
                ),
                follow_redirects=True,
            )
            response.raise_for_status()
        except Exception as e:
            log_error("KETO", "keto_client", "delete_relation", f"{str(e)}")
            raise

    async def patch_relations(
        self, relation_tuples_with_action: list[RelationTupleWithAction]
    ):
        try:
            response = await self.client.patch(
                url=self.relationships_write_url,
                json=[
                    relation_tuple_with_action.model_dump(mode="json")
                    for relation_tuple_with_action in relation_tuples_with_action
                ],
                follow_redirects=True,
            )
            response.raise_for_status()
        except Exception as e:
            log_error("KETO", "keto_client", "patch_relations", f"{str(e)}")
            raise


def get_keto_client(request: Request) -> KetoClient:
    return request.app.state.keto_client
