# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import asyncio
import secrets
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from main import HTTPException
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.user_context import get_user_laui, set_user_laui
from src.common.exceptions import (
    InvalidArgumentError,
    NotFoundError,
)
from src.common.logger.logger import log_error, log_info
from src.common.utils import (
    decode_data,
    delete_cookie,
    encode_data,
    load_system_config,
    set_cookie,
)
from src.core.admin.api_request import AdminCreateUserRequest
from src.core.admin.service import AdminService, get_admin_service
from src.core.api.routes.embed import embed_router
from src.core.api.utils import ClientRedirectParams, RedirectHandler, get_redirect_handler
from src.core.ee.iam.auth.api_request import (
    AuthConfigResponse,
    AuthRequest,
    LoginRequest,
    LoginSource,
    RedirectWithCodeRequest,
    SignupRequest,
    TokenRequest,
)
from src.core.ee.iam.auth.auth_code_dict import AuthCodeDict, get_auth_code_dict
from src.core.ee.iam.auth.service import AuthService, get_auth_service
from src.core.ee.iam.session.service import SessionService, get_session_service
from src.core.ee.iam.user.repo import UserRepository, get_user_repository
from src.core.ee.iam.user.schema import User
from src.core.ee.iam.user.service import UserService, get_user_service
from src.core.email.schema import Email
from src.core.email.service import EmailService, get_email_service

auth_router = APIRouter()


@auth_router.get("/auth/config", response_model=AuthConfigResponse)
async def auth_config():
    """
    What a client should draw before anybody has signed in.

    Unauthenticated on purpose: the client that needs this is the one with no
    session. It reports only which doors are open, never who is behind them.
    """
    log_info("api", "auth_router", "auth_config", f"user={get_user_laui()} payload={{}}")
    config = load_system_config()
    return AuthConfigResponse(
        sso_enabled=config.get("sso_enabled", False),
        signup_enabled=config.get("signup_enabled", False),
    )


def _assert_signup_available(config: dict) -> None:
    if not config.get("signup_enabled", False):
        raise InvalidArgumentError(message="signup is not enabled on this instance")
    if config.get("sso_enabled", False):
        raise InvalidArgumentError(
            message="signup is handled by the identity provider when sso is enabled"
        )


@auth_router.post("/signup")
async def signup_user(
    request: SignupRequest,
    admin_service: AdminService = Depends(get_admin_service),
    user_repo: UserRepository = Depends(get_user_repository),
):
    # Checked before the try so a refused signup is a plain 400, not logged as an error.
    _assert_signup_available(load_system_config())
    try:
        set_user_laui((await user_repo.find_system_user()).laui)
        await admin_service.create_user(
            AdminCreateUserRequest(
                username=request.username,
                password=request.password,
                email=request.email,
            )
        )
        return "user created"
    except Exception as e:
        log_error(
            "api",
            "auth_router",
            "signup",
            f"user={get_user_laui()} payload={{username={request.username}, password=***}}",
            e,
        )
        raise e


@auth_router.post("/login")
async def login_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    auth_service: AuthService = Depends(get_auth_service),
    user_service: UserService = Depends(get_user_service),
    redirect_handler: RedirectHandler = Depends(get_redirect_handler),
):
    log_info(
        "api",
        "auth_router",
        "login",
        f"user={get_user_laui()} payload={{username={username}, password=***}}",
    )

    session = request.cookies.get("session")
    if session:
        session_data = decode_data(session)
        user = User(**session_data)
        response = RedirectResponse(
            url=redirect_handler.get_backend_redirect_with_code_url(user.laui),
            status_code=303,
        )

    config = load_system_config()
    sso_enabled = config.get("sso_enabled", False)
    if sso_enabled:
        user = await user_service.get_user_by_username(username)
        if not user.user_type:
            raise InvalidArgumentError(message="non root users must login using sso")

    request = LoginRequest(username=username, password=unquote(password))
    user = await auth_service.login_user(request=request)

    response = RedirectResponse(
        url=redirect_handler.get_backend_redirect_with_code_url(user.laui),
        status_code=303,
    )
    set_cookie(
        response=response,
        key="session",
        value=encode_data(data=user.model_dump(by_alias=True, exclude=["license_laui"])),
        age=30 * 24 * 60,
    )
    return response


@auth_router.get("/auth")
async def auth(
    request: Request,
    auth_request: Annotated[AuthRequest, Query()],
    redirect_handler: RedirectHandler = Depends(get_redirect_handler),
):
    config = load_system_config()
    sso_enabled = config.get("sso_enabled", False)
    if not sso_enabled and auth_request.login_source == LoginSource.SSO:
        raise InvalidArgumentError(message="sso login is not enabled")

    log_info(
        "api", "auth_router", "auth", f"user={get_user_laui()} payload={auth_request.model_dump()}"
    )

    session_cookie = request.cookies.get("session")

    if session_cookie:
        session_data = decode_data(session_cookie)
        user = User(**session_data)
        redirect_url = redirect_handler.get_backend_redirect_with_code_url(user.laui)
        response = RedirectResponse(url=redirect_url, status_code=303)
        set_cookie(
            response=response,
            key="oauth_flow",
            value=encode_data(data=auth_request.model_dump()),
            age=5,
        )
        return response

    redirect_url = (
        redirect_handler.get_sso_login_url(state=auth_request.state)
        if auth_request.login_source == LoginSource.SSO
        else redirect_handler.get_frontend_login_url(client=auth_request.client)
    )

    response = RedirectResponse(url=redirect_url, status_code=303)

    set_cookie(
        response=response,
        key="oauth_flow",
        value=encode_data(data=auth_request.model_dump()),
        age=5,
    )

    return response


@auth_router.get("/redirect-with-code")
async def redirect_with_code(
    request: Request,
    query: Annotated[RedirectWithCodeRequest, Query()],
    response: Response,
    auth_code_dict: AuthCodeDict = Depends(get_auth_code_dict),
    user_service: UserService = Depends(get_user_service),
    email_service: EmailService = Depends(get_email_service),
    redirect_handler: RedirectHandler = Depends(get_redirect_handler),
):

    log_info(
        "api",
        "auth_router",
        "redirect_with_code",
        f"user={get_user_laui()} payload={query.model_dump()}",
    )

    oauth_flow_cookie = request.cookies.get("oauth_flow")
    if not oauth_flow_cookie:
        response.status_code = 403
        return response
    oauth_flow_cookie_data = decode_data(oauth_flow_cookie)
    auth_request_instance = AuthRequest(**oauth_flow_cookie_data)

    if auth_request_instance.login_source == LoginSource.SSO:
        if not query.code or not query.state or query.state != auth_request_instance.state:
            response.status_code = 400
            return response
        redirect_url = redirect_handler.get_client_redirect_url(
            ClientRedirectParams(
                redirect_uri=auth_request_instance.redirect_uri,
                login_source=LoginSource.SSO,
                code=query.code,
                state=query.state,
            )
        )
        return RedirectResponse(url=redirect_url, status_code=303)

    config = load_system_config()
    totp_enabled = config.get("totp_enabled", False)

    if auth_request_instance.completed:
        redirect_url = redirect_handler.get_client_redirect_url(
            ClientRedirectParams(
                redirect_uri=auth_request_instance.redirect_uri,
                code=auth_request_instance.code,
                state=auth_request_instance.state,
                email=auth_request_instance.email,
            )
        )
        return RedirectResponse(url=redirect_url, status_code=303)

    if not query.user_laui:
        return HTTPException(status_code=400, detail="cookie tampered")

    try:
        user_laui = query.user_laui
        user_email = None
        if totp_enabled:
            user_email = (await user_service.find_user(laui=PydanticObjectId(user_laui))).email

        while True:
            try:
                user_code_details = await auth_code_dict.lookup(user_laui)
            except NotFoundError:
                break
            status = user_code_details.get("status")
            code = user_code_details.get("code")
            if status == "done":
                auth_request_instance.code = None if totp_enabled else code
                auth_request_instance.email = user_email if totp_enabled else None
                auth_request_instance.completed = True
                redirect_url = redirect_handler.get_client_redirect_url(
                    ClientRedirectParams(
                        redirect_uri=auth_request_instance.redirect_uri,
                        code=auth_request_instance.code,
                        state=auth_request_instance.state,
                        email=auth_request_instance.email,
                    )
                )
                response = RedirectResponse(url=redirect_url, status_code=303)
                set_cookie(
                    response=response,
                    key="oauth_flow",
                    value=encode_data(auth_request_instance.model_dump()),
                    age=5,
                )
                return response
            await asyncio.sleep(1)

        random_code = secrets.token_hex(6)
        await auth_code_dict.insert(key=random_code, value={"user_laui": user_laui})
        await auth_code_dict.insert(
            key=user_laui,
            value={"code": random_code, "status": "pending" if totp_enabled else "done"},
        )

        if totp_enabled:
            email_service.send_email(
                email=Email(
                    to=user_email,
                    subject="Verfication code from LeastActionLabs",
                    message=f"The verfication code is {random_code}",
                )
            )

            await auth_code_dict.insert_with_keep_ttl(
                key=user_laui, value={"code": random_code, "status": "done"}
            )

        auth_request_instance.code = random_code if not totp_enabled else None
        auth_request_instance.email = user_email if totp_enabled else None
        auth_request_instance.completed = True

        redirect_url = redirect_handler.get_client_redirect_url(
            ClientRedirectParams(
                redirect_uri=auth_request_instance.redirect_uri,
                code=auth_request_instance.code,
                state=auth_request_instance.state,
                email=auth_request_instance.email,
            )
        )

        response = RedirectResponse(url=redirect_url, status_code=303)
        set_cookie(
            response=response,
            key="oauth_flow",
            value=encode_data(auth_request_instance.model_dump()),
            age=5,
        )

        return response
    except Exception as e:
        await auth_code_dict.delete(key=query.user_laui)
        log_error("api", "auth_router", "redirect_with_code", f"{str(e)}")
        return HTTPException(status_code=500, detail="Internal server error")


@auth_router.get("/get-mcp-token")
async def get_mcp_token(
    request: Request, session_service: SessionService = Depends(get_session_service)
):
    log_info("api", "auth_router", "get_mcp_token", f"user={get_user_laui()} payload={{}}")
    token = request.cookies.get("frontend_token")
    if not token:
        return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
    try:
        session_service.verify_jwt_token(token)
        return {"access_token": token}
    except ValueError:
        return JSONResponse(status_code=401, content={"detail": "Invalid token"})


@auth_router.post("/token")
async def get_token(
    request: TokenRequest, response: Response, auth_service: AuthService = Depends(get_auth_service)
):
    log_info(
        "api", "auth_router", "token", f"user={get_user_laui()} payload={request.model_dump()}"
    )
    try:
        session = await auth_service.create_session(token_request=request)
        set_cookie(
            response=response, key="frontend_token", value=session.access_token, age=7 * 24 * 60
        )
        delete_cookie(response=response, key="oauth_flow")
        return {"must_change_password": session.user.must_change_password}
    except Exception as e:
        print(e)
        return JSONResponse(status_code=500, content={"detail": str(e)})


@auth_router.post("/logout")
async def logout(
    response: Response, request: Request, auth_code_dict: AuthCodeDict = Depends(get_auth_code_dict)
):
    log_info("api", "auth_router", "logout", f"user={get_user_laui()} payload={{}}")
    delete_cookie(response=response, key="frontend_token")
    delete_cookie(response=response, key="oauth_flow")
    delete_cookie(response=response, key="session")

    try:
        session_cookie = request.cookies.get("session")
        user = User(**decode_data(session_cookie))
        await auth_code_dict.delete(user.laui)
    except Exception:
        pass
    return "logged out"


"""
# How long a mailed verification code is worth anything. Long enough to switch
# to a mail app and back, short enough that an abandoned signup does not sit in
# redis for the afternoon.
SIGNUP_CODE_TTL_SECONDS = 15 * 60

# Guesses allowed against one code before the pending signup is thrown away and
# the person has to start again. A six-character code is 16.7M possibilities;
# this is what stops someone walking through them.
SIGNUP_MAX_VERIFY_ATTEMPTS = 5

# The same answer whether or not the address is already registered. Signup is a
# public route, so an honest "that email is taken" would turn it into a tool for
# asking who holds an account here.
NEUTRAL_SIGNUP_DETAIL = "If that email address can be used, a verification code is on its way."
def _signup_key(email: str) -> str:
    #Where a pending signup lives in redis, keyed so it cannot collide with an auth code.
    return f"signup:{email.strip().lower()}"

# _assert_signup_available lives above `signup_user`, near the top of this file.


@auth_router.post("/signup", response_model=SignupResponse)
async def signup(
    request: SignupRequest,
    auth_code_dict: AuthCodeDict = Depends(get_auth_code_dict),
    user_service: UserService = Depends(get_user_service),
    email_service: EmailService = Depends(get_email_service),
):

    # First half of signup: prove the address exists before anything is created.
    # Nothing is written to the database here. The account is built in
    # `/signup/verify`, once a code mailed to the address has come back, so a
    # mistyped or invented address costs a redis key that expires rather than a
    # user row and a licence seat that do not.
    log_info(
        "api",
        "auth_router",
        "signup",
        f"user={get_user_laui()} payload={{username={request.username}, "
        f"email={request.email}, password=***}}",
    )
    _assert_signup_available(load_system_config())

    # A taken username has to be said out loud, because the person cannot pick
    # a different one otherwise. It gives away far less than an address does.
    try:
        await user_service.get_user_by_username(request.username)
        raise ConflictError(message=f"user with username: {request.username} already exists")
    except NotFoundError:
        pass

    email_taken = True
    try:
        await user_service.get_user_by_email(request.email)
    except NotFoundError:
        email_taken = False

    if email_taken:
        # Same response as a fresh address. The person who actually owns the
        # address is told what happened; whoever typed it is told nothing.
        email_service.send_email(
            email=Email(
                to=request.email,
                subject="Your LeastActionLabs account",
                message=(
                    "Somebody tried to create an account with this email address, "
                    "but one already exists. Sign in instead, or reset your password "
                    "if you cannot remember it."
                ),
            )
        )
        return SignupResponse(detail=NEUTRAL_SIGNUP_DETAIL)

    code = secrets.token_hex(3).upper()
    await auth_code_dict.insert(
        key=_signup_key(request.email),
        value={
            "username": request.username,
            "email": request.email,
            # Hashed on arrival so the typed password is never what sits in
            # redis. This is the same unsalted sha256 the users collection
            # already stores, matched deliberately rather than improved on:
            # `password_pre_hashed` then carries it through untouched.
            "password": hashlib.sha256(request.password.encode()).hexdigest(),
            "code": code,
            "attempts": 0,
            # The TTL is on the key, but a wrong guess rewrites the key, and
            # rewriting resets the TTL. The deadline is kept in the value so it
            # can survive that — see `/signup/verify`.
            "expires_at": time.time() + SIGNUP_CODE_TTL_SECONDS,
        },
        expire_seconds=SIGNUP_CODE_TTL_SECONDS,
    )
    email_service.send_email(
        email=Email(
            to=request.email,
            subject="Verification code from LeastActionLabs",
            message=f"The verification code is {code}",
        )
    )
    return SignupResponse(detail=NEUTRAL_SIGNUP_DETAIL)


@auth_router.post("/signup/verify", response_model=SignupVerifyResponse)
async def signup_verify(
    request: SignupVerifyRequest,
    auth_code_dict: AuthCodeDict = Depends(get_auth_code_dict),
    admin_service: AdminService = Depends(get_admin_service),
    user_service: UserService = Depends(get_user_service),
    user_repo: UserRepository = Depends(get_user_repository)
):
    # Second half of signup: create the account, and answer plainly that it exists.
    # This used to return the 303 `/login` returns, on the reasoning that a client
    # which already handles login would need no new code path. It needed one
    # anyway: that redirect ends at `/redirect-with-code`, which refuses anything
    # without an `oauth_flow` cookie, and only `GET /auth` sets one. Signup does
    # not go through `/auth`, so following the redirect landed every caller on a
    # bodyless 403 — after the account had been created, which made it look like
    # signup had failed when it had just succeeded.

    # So: JSON. The `session` cookie still goes out, because `GET /auth`
    # short-circuits when it sees one, which lets the sign-in that follows skip
    # the password form.
    log_info(
        "api",
        "auth_router",
        "signup_verify",
        f"user={get_user_laui()} payload={{email={request.email}, code=***}}",
    )
    _assert_signup_available(load_system_config())

    key = _signup_key(request.email)
    try:
        pending = await auth_code_dict.lookup(key)
    except NotFoundError:
        raise AuthenticationError(message="verification code is invalid or has expired")

    if pending.get("code") != request.code:
        attempts = int(pending.get("attempts", 0)) + 1
        remaining = int(pending.get("expires_at", 0) - time.time())
        if attempts >= SIGNUP_MAX_VERIFY_ATTEMPTS or remaining <= 0:
            await auth_code_dict.delete(key=key)
        else:
            # Re-inserted with the time that was left rather than a fresh TTL,
            # so guessing cannot be used to keep a pending signup alive.
            pending["attempts"] = attempts
            await auth_code_dict.insert(key=key, value=pending, expire_seconds=remaining)
        raise AuthenticationError(message="verification code is invalid or has expired")

    # One-time: gone before the account is created, so a replayed request
    # cannot reach `create_user` twice.
    await auth_code_dict.delete(key=key)

    # Through AdminService, which allocates the licence seat and adds the user
    # to the licence's user_list in one transaction. Skipping it would produce
    # a user the licence middleware refuses to let in.
    set_user_laui((await user_repo.find_system_user()).laui)
    create_user_response = await admin_service.create_user(
        request=AdminCreateUserRequest(
            username=pending["username"],
            email=pending["email"],
            password=pending["password"],
        ),
        password_pre_hashed=True,
    )

    user = await user_service.find_user(laui=PydanticObjectId(create_user_response.user_laui))
    response = JSONResponse(
        content=SignupVerifyResponse(
            username=user.username,
            detail="Your account is ready. Sign in to continue.",
        ).model_dump()
    )
    set_cookie(
        response=response,
        key="session",
        value=encode_data(data=user.model_dump(by_alias=True, exclude=["license_laui"])),
        age=30 * 24 * 60
    )
    return response
"""
