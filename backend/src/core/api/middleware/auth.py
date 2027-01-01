# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse, Response
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.thread_context import THREAD_HEADER, thread_context
from src.common.context_vars.user_context import user_context
from src.common.exceptions import LAException
from src.core.ee.iam.session.service import get_session_service
from src.core.ee.iam.user.repo import get_user_repository


# Everything needs a session except these. The auth routes are the ones a caller
# uses before it has a session (see src/core/api/routes/auth.py), so they cannot
# require one. Matched exactly, so a new route is private unless it is added here.
PUBLIC_ROUTES = frozenset(
    {
        # src/core/api/routes/auth.py
        "/api/v1/auth/config",
        "/api/v1/signup",
        "/api/v1/login",
        "/api/v1/auth",
        "/api/v1/redirect-with-code",
        "/api/v1/get-mcp-token",
        "/api/v1/token",
        "/api/v1/logout",
        # container healthcheck (docker-compose); says nothing beyond "up"
        "/api/v1/health",
        # MCP clients probe this before connecting and must get its fixed 404 back
        # (main.py), not a 401, or they try OAuth instead of the Bearer token.
        "/.well-known/oauth-authorization-server",
    }
)


def _is_public(path: str) -> bool:
    return path.rstrip("/") in PUBLIC_ROUTES


async def auth_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:

    if request.method == "OPTIONS":
        return await call_next(request)

    if _is_public(request.url.path):
        return await call_next(request)

    session_service = get_session_service(request)

    if request.url.path.startswith("/mcp"):
        auth_header = request.headers.get("authorization", "")
        token = auth_header[7:] if auth_header.startswith("Bearer ") else None
        missing_token_detail = "Missing or invalid Authorization Bearer token"
    else:
        token = request.cookies.get("frontend_token")
        missing_token_detail = "Missing frontend token in cookies"

    if not token:
        return JSONResponse(
            status_code=401, content={"message": "Unauthenticated", "detail": missing_token_detail}
        )
    try:
        claims = session_service.verify_jwt_token(token)
        request.state.token_claims = claims
        user_repo = get_user_repository(request)
        root_user = await user_repo.find_root_user()
        system_user = await user_repo.find_system_user()
        user = await user_repo.find_user(PydanticObjectId(claims.sub))
        # Which agent conversation this is on behalf of, if any. Set for both hops
        # (/mcp from the engine, /api/v1/am from an MCP tool) so downstream code can
        # tag what it creates without the model having to pass a thread argument.
        with (
            user_context(
                user=user,
                root_user_laui=root_user.laui if root_user else None,
                system_user_laui=system_user.laui,
                token=token,
            ),
            thread_context(request.headers.get(THREAD_HEADER)),
        ):
            return await call_next(request)
    except ValueError as e:
        return JSONResponse(
            status_code=401,
            content={"message": "Unauthorized", "detail": f"Token verification failed: {str(e)}"},
        )
    except LAException as e:
        return JSONResponse(
            status_code=e.http_status_code, content={"message": e.message, "detail": e.detail}
        )
    except Exception as e:
        return JSONResponse(
            status_code=500, content={"message": "Internal server error", "detail": f"{str(e)}"}
        )
