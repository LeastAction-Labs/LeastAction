# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from enum import Enum
from typing import Literal, Optional, Union

from pydantic import BaseModel, EmailStr, Field, model_validator

from src.common.exceptions import InvalidArgumentError
from src.core.ee.iam.auth.credentials.credentials import (
    AuthorizationCodeCredentials,
    RefreshTokenCredentials,
    UsernamePasswordCredentials,
)
from src.core.ee.iam.user.schema import User


class LoginSource(str, Enum):
    NATIVE = "native"
    SSO = "sso"


class Client(str, Enum):
    NATIVE = "native"


class AuthRequest(BaseModel):
    client: Client = Client.NATIVE
    redirect_uri: str
    state: str
    login_source: LoginSource = LoginSource.NATIVE
    completed: bool = False
    code: Optional[str] = None
    email: Optional[str] = None


LoginRequest = UsernamePasswordCredentials


class RedirectWithCodeRequest(BaseModel):
    user_laui: Optional[str] = None
    code: Optional[str] = None
    state: Optional[str] = None


Credentials = Union[RefreshTokenCredentials, AuthorizationCodeCredentials]


class TokenRequest(BaseModel):
    grant_type: Literal["refresh_token", "authorization_code"]
    credentials: Credentials

    @model_validator(mode="after")
    def validations(self):
        if self.grant_type == "refresh_token" and not isinstance(
            self.credentials, RefreshTokenCredentials
        ):
            error_msg = f"if grant type is {self.grant_type}: then token_string must be passed in credentials."
            raise InvalidArgumentError(error_msg)

        if self.grant_type == "authorization_code" and (
            not isinstance(self.credentials, AuthorizationCodeCredentials)
        ):
            error_msg = f"if grant type is {self.grant_type}: then code , provider and state must be passed in credentials."
            raise InvalidArgumentError(error_msg)
        return self


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "Bearer"
    user: User


class SignupRequest(BaseModel):
    """
    Everything a stranger is allowed to choose when creating their own account.

    Deliberately narrow, and that is the whole point of the model existing.
    `CreateUser` also carries `user_type`, `is_active`, `license_laui` and
    `allowed_mcp_tools`; accepting it on a public route would let the caller
    pick its own privileges and its own licence. Signup takes these three
    fields and the server decides the rest.
    """

    username: str = Field(min_length=3, max_length=255)
    email: EmailStr
    password: str = Field(min_length=6)


class SignupVerifyRequest(BaseModel):
    """The second half of signup: the address, and the code that was mailed to it."""

    email: EmailStr
    code: str = Field(min_length=1, max_length=64)


class SignupResponse(BaseModel):
    detail: str


class SignupVerifyResponse(BaseModel):
    """
    What a client gets once the account exists.

    Deliberately NOT the 303 `/login` answers with. That redirect ends at
    `/redirect-with-code`, which refuses anything arriving without an
    `oauth_flow` cookie — and only `GET /auth` sets one, which signup never
    goes through. Mirroring login's response therefore produced a bodyless
    403 for every caller that had not already started a login flow. A client
    signs in next with the password the person chose moments earlier.
    """

    username: str
    detail: str


class AuthConfigResponse(BaseModel):
    """
    What a client needs to know before it can draw a sign-in screen.

    Read without a session, because a client that has never signed in is
    exactly the one that needs the answer: whether to show a password form or
    hand the person to an identity provider, and whether to offer signup.
    """

    sso_enabled: bool
    signup_enabled: bool
