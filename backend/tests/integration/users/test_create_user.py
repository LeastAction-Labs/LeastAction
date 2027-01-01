# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
import hashlib

import pytest
from fastapi.testclient import TestClient
from pydantic_mongo import PydanticObjectId

from src.common.exceptions import NotFoundError
from src.core.db.types import MongoDatabase
from src.core.ee.iam.session.service import SessionService
from src.core.ee.iam.user.repo import UserRepository
from src.core.ee.iam.user.schema import CreateUser, UserType
from src.core.ee.iam.user.service import UserService
from src.core.ee.license.repo import LicenseRepository
from src.core.ee.license.schema import LicenseClaims, LicenseTier, LicenseUploadRequest
from src.core.ee.license.service import LicenseService
from tests.integration.schema import TestRequest
from tests.integration.utils import execute_request

pytestmark = pytest.mark.anyio


async def test_create_user(client: TestClient, test_database: MongoDatabase):

    # create account item
    response = execute_request(
        client=client,
        request=TestRequest(
            url="/api/v1/catalog/create",
            method="post",
            json={"item_type": "folder.account", "name": "a", "is_root": True},
        ),
    )
    assert response.status_code == 200

    license_repo = LicenseRepository(test_database)
    license_service = LicenseService(license_repo)
    user_service = UserService(
        user_repo=UserRepository(test_database), license_service=license_service
    )

    # create root user
    root_user_email = "root_user@gmail.com"
    root_user_username = "root_user"
    root_user_password = "password"
    root_user = None
    try:
        root_user = await user_service.get_user_by_email(root_user_email)
    except Exception:
        await user_service.create_user(
            user=CreateUser(
                username=root_user_username,
                email=root_user_email,
                password=root_user_password,
                user_type=UserType.ROOT,
            )
        )
        root_user = await user_service.get_user_by_email(root_user_email)

    license_claims = LicenseClaims(
        permanent_seats=100,
        trial_seats=0,
        tier=LicenseTier.BUSINESS,
        instance_id=PydanticObjectId(root_user.laui),
    )
    import jwt

    license_id = jwt.encode(
        license_claims.model_dump(mode="json"), SessionService.load_private_key(), algorithm="RS256"
    )
    license_upload_body = LicenseUploadRequest(
        license_id=license_id, public_key=SessionService.load_public_key()
    )

    response = execute_request(
        client=client,
        request=TestRequest(
            url="/api/v1/admin/license/upload", method="post", json=license_upload_body.model_dump()
        ),
    )

    test_user_username = "test_user"
    test_user_email = "test_user@gmail.com"

    try:
        await user_service.get_user_by_email(test_user_email)
    except Exception:
        response = execute_request(
            client=client,
            request=TestRequest(
                url="/api/v1/admin/user/create",
                method="post",
                json={"username": test_user_username, "email": test_user_email},
            ),
        )
        assert response.status_code == 200

    response = execute_request(
        client=client,
        request=TestRequest(
            url="/api/v1/admin/user/create",
            method="post",
            json={"username": test_user_username, "email": test_user_email},
        ),
    )
    assert response.status_code == 409
    assert response.json()["message"] == f"user with username: {test_user_username} already exists"

    response = execute_request(
        client=client,
        request=TestRequest(
            url="/api/v1/admin/user/create",
            method="post",
            json={"username": test_user_username, "email": "a" + test_user_email},
        ),
    )
    assert response.status_code == 409
    assert response.json()["message"] == f"user with username: {test_user_username} already exists"

    response = execute_request(
        client=client,
        request=TestRequest(
            url="/api/v1/admin/user/create",
            method="post",
            json={"username": "a" + test_user_username, "email": test_user_email + ""},
        ),
    )
    assert response.status_code == 409
    assert response.json()["message"] == f"user with email: {test_user_email} already exists"


class FakeEmailService:
    """
    Stands in for SMTP, which the test stack does not run.

    `get_email_service` is a plain `request.app.state` lookup, so swapping the
    attribute is the whole stub. It doubles as the only way a test can learn a
    verification code: the code is generated inside the route, stored hashed
    nowhere and mailed once, so the mailbox is the only place it surfaces.

    Without this, any test that reaches `send_email` dials smtp.gmail.com.
    """

    def __init__(self):
        self.sent: list = []

    def send_email(self, email):
        self.sent.append(email)

    def code_for(self, address: str) -> str:
        for email in reversed(self.sent):
            if email.to == address and "verification code is" in email.message:
                return email.message.rsplit(" ", 1)[1]
        raise AssertionError(f"no verification code was mailed to {address}")

    def messages_to(self, address: str) -> list[str]:
        return [email.message for email in self.sent if email.to == address]


def use_system_config(monkeypatch, **overrides):
    """
    Point every module that reads system.yml at a config of this test's choosing.

    There is no tidier way in. `load_system_config` re-reads the file on every
    call and each module imports the symbol by name, so there is no single
    chokepoint — and rewriting config/system.yml is not an option, because it
    is a bind mount shared with the celery workers and every parallel test.
    """
    from src.common.utils import load_system_config

    config = load_system_config()
    config.update(overrides)
    for module in (
        "src.core.api.routes.auth",
        "src.core.admin.service",
        "src.core.api.routes.admin",
    ):
        monkeypatch.setattr(f"{module}.load_system_config", lambda: config)
    return config


def use_fake_email(monkeypatch) -> FakeEmailService:
    from main import app

    fake = FakeEmailService()
    monkeypatch.setattr(app.state, "email_service", fake, raising=False)
    return fake


async def licensed_instance(client: TestClient, test_database: MongoDatabase):
    """
    The account item, root user and licence that must exist before any user can.

    Idempotent, because nothing drops the test database between files and these
    tests must not care whether `test_create_user` ran first.
    """
    import jwt

    execute_request(
        client=client,
        request=TestRequest(
            url="/api/v1/catalog/create",
            method="post",
            json={"item_type": "folder.account", "name": "a", "is_root": True},
        ),
    )

    license_repo = LicenseRepository(test_database)
    license_service = LicenseService(license_repo)
    user_service = UserService(
        user_repo=UserRepository(test_database), license_service=license_service
    )

    root_user_email = "root_user@gmail.com"
    try:
        root_user = await user_service.get_user_by_email(root_user_email)
    except Exception:
        await user_service.create_user(
            user=CreateUser(
                username="root_user",
                email=root_user_email,
                password="password",
                user_type=UserType.ROOT,
            )
        )
        root_user = await user_service.get_user_by_email(root_user_email)

    try:
        await license_service.get_vacant_license()
    except Exception:
        license_claims = LicenseClaims(
            permanent_seats=100,
            trial_seats=0,
            tier=LicenseTier.BUSINESS,
            instance_id=PydanticObjectId(root_user.laui),
        )
        license_id = jwt.encode(
            license_claims.model_dump(mode="json"),
            SessionService.load_private_key(),
            algorithm="RS256",
        )
        execute_request(
            client=client,
            request=TestRequest(
                url="/api/v1/admin/license/upload",
                method="post",
                json=LicenseUploadRequest(
                    license_id=license_id, public_key=SessionService.load_public_key()
                ).model_dump(),
            ),
        )

    return user_service, license_service


async def signup(unauthenticated_client: TestClient, **payload):
    """
    POST /signup, bypassing `execute_request`.

    `execute_request` calls `response.json()` to log the body; these two routes are
    driven raw so a refusal is asserted on its own status rather than on whatever the
    logging helper makes of it.
    """
    return unauthenticated_client.post("/api/v1/signup", json=payload)


async def verify(unauthenticated_client: TestClient, email: str, code: str):
    """
    POST /signup/verify.

    No `follow_redirects=False` any more: this answers 200 JSON. It used to return
    login's 303, which ends at `/redirect-with-code` — a route that refuses anything
    arriving without an `oauth_flow` cookie, so following it landed on a bodyless 403
    AFTER the account had been created.
    """
    return unauthenticated_client.post("/api/v1/signup/verify", json={"email": email, "code": code})


async def test_signup_is_refused_unless_the_instance_opted_in(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """An install that has not set signup_enabled does not accept strangers."""
    user_service, _ = await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=False, sso_enabled=False)
    use_fake_email(monkeypatch)

    email = "opted_out@gmail.com"
    response = await signup(
        unauthenticated_client, username="opted_out", email=email, password="correct-horse"
    )
    assert response.status_code == 400
    assert response.json()["message"] == "signup is not enabled on this instance"

    with pytest.raises(NotFoundError):
        await user_service.get_user_by_email(email)


async def test_signup_is_refused_when_sso_owns_registration(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """
    With SSO on, accounts are provisioned on first login from the provider.

    A second door here would mint accounts the provider has never heard of, so
    signup closes even when the instance has otherwise opted in.
    """
    await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=True)
    use_fake_email(monkeypatch)

    response = await signup(
        unauthenticated_client, username="sso_user", email="sso_user@gmail.com", password="hunter22"
    )
    assert response.status_code == 400
    assert (
        response.json()["message"]
        == "signup is handled by the identity provider when sso is enabled"
    )


async def test_signup_verify_creates_a_licensed_user_and_signs_them_in(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """
    The happy path, asserted all the way down to the licence.

    Both halves of the seat matter: `license_laui` on the user AND the user in
    the licence's `user_list`. The licence middleware checks both, so a test
    that only looked at the user document would pass for an account nobody can
    actually sign in to.
    """
    user_service, license_service = await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    mailbox = use_fake_email(monkeypatch)

    username = "new_starter"
    email = "new_starter@gmail.com"
    password = "a-chosen-password"

    response = await signup(
        unauthenticated_client, username=username, email=email, password=password
    )
    assert response.status_code == 200
    assert response.json()["detail"] == (
        "If that email address can be used, a verification code is on its way."
    )

    # Nothing exists yet: an unverified address costs a redis key, not a row.
    with pytest.raises(NotFoundError):
        await user_service.get_user_by_email(email)

    response = await verify(unauthenticated_client, email, mailbox.code_for(email))

    # Plain JSON naming the account that now exists. The `session` cookie still rides
    # along, because `GET /auth` short-circuits when it sees one — which is what lets
    # the sign-in that follows skip the password form.
    assert response.status_code == 200
    assert response.json()["username"] == username
    assert "session=" in response.headers.get("set-cookie", "")

    user = await user_service.get_user_by_email(email)
    assert user.license_laui is not None
    license = await license_service.get_license(license_laui=user.license_laui)
    assert PydanticObjectId(user.laui) in license.user_list

    # Hashed once, not twice: the digest held in redis went in untouched, so
    # the password the person typed is the one that will let them back in.
    assert user.password == hashlib.sha256(password.encode()).hexdigest()

    # They chose it themselves, so there is nothing to force a change of.
    assert user.must_change_password is False

    # The code is one-time — a replayed request cannot create a second account.
    replay = await verify(unauthenticated_client, email, mailbox.code_for(email))
    assert replay.status_code == 401


async def test_signup_ignores_privileged_fields_in_the_body(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """
    The reason `SignupRequest` exists rather than reusing `CreateUser`.

    `CreateUser` carries user_type, is_active, license_laui and
    allowed_mcp_tools. On a public route those are the caller's own privileges
    and the caller's own licence, so a body that sets them must be answered
    with an ordinary account and nothing else.
    """
    user_service, license_service = await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    mailbox = use_fake_email(monkeypatch)

    email = "over_poster@gmail.com"
    response = await signup(
        unauthenticated_client,
        username="over_poster",
        email=email,
        password="not-an-admin",
        user_type="root",
        is_active=False,
        must_change_password=True,
        allowed_mcp_tools=["*"],
        license_laui=str(PydanticObjectId()),
    )
    assert response.status_code == 200

    response = await verify(unauthenticated_client, email, mailbox.code_for(email))
    assert response.status_code == 200

    user = await user_service.get_user_by_email(email)
    assert user.user_type is None
    assert user.is_active is True
    assert user.allowed_mcp_tools is None

    # The licence is the server's to hand out, and it handed out a real one.
    license = await license_service.get_vacant_license()
    assert user.license_laui == PydanticObjectId(license.laui)
    assert PydanticObjectId(user.laui) in license.user_list

    # The root user is still the one the instance was set up with.
    root_user = await user_service.get_user_by_email("root_user@gmail.com")
    assert PydanticObjectId(root_user.laui) != PydanticObjectId(user.laui)


async def test_signup_verify_refuses_a_wrong_code_and_gives_up_after_five(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """Guessing is bounded, and a wrong guess creates nothing."""
    user_service, _ = await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    mailbox = use_fake_email(monkeypatch)

    email = "guesser@gmail.com"
    assert (
        await signup(unauthenticated_client, username="guesser", email=email, password="letmein12")
    ).status_code == 200
    real_code = mailbox.code_for(email)

    for _ in range(5):
        response = await verify(unauthenticated_client, email, "000000")
        assert response.status_code == 401
        assert response.json()["message"] == "verification code is invalid or has expired"
        with pytest.raises(NotFoundError):
            await user_service.get_user_by_email(email)

    # The fifth wrong guess threw the pending signup away, so the code that was
    # actually mailed is worth nothing either.
    response = await verify(unauthenticated_client, email, real_code)
    assert response.status_code == 401
    with pytest.raises(NotFoundError):
        await user_service.get_user_by_email(email)


async def test_signup_verify_refuses_an_address_that_never_started(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """/signup/verify cannot be used on its own to conjure an account."""
    await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    use_fake_email(monkeypatch)

    response = await verify(unauthenticated_client, "never_asked@gmail.com", "ABC123")
    assert response.status_code == 401
    assert response.json()["message"] == "verification code is invalid or has expired"


async def test_signup_does_not_reveal_that_an_email_is_taken(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """
    A registered address gets the same answer a fresh one does.

    Otherwise /signup is a public endpoint for asking whether a given person
    holds an account here. The owner of the address is told instead.
    """
    await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    mailbox = use_fake_email(monkeypatch)

    email = "already_here@gmail.com"
    assert (
        await signup(
            unauthenticated_client, username="already_here", email=email, password="first-time"
        )
    ).status_code == 200
    assert (await verify(unauthenticated_client, email, mailbox.code_for(email))).status_code == 200

    fresh = await signup(
        unauthenticated_client,
        username="fresh_name",
        email="not_here_yet@gmail.com",
        password="a-password",
    )
    taken = await signup(
        unauthenticated_client, username="another_name", email=email, password="second-time"
    )

    assert taken.status_code == fresh.status_code == 200
    assert taken.json() == fresh.json()

    # No usable code was issued for the taken address; the owner got a notice.
    assert any("already exists" in message for message in mailbox.messages_to(email))
    with pytest.raises(AssertionError):
        mailbox.code_for(email)


async def test_signup_says_plainly_when_a_username_is_taken(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    """
    Unlike the address, a taken username is reported.

    It has to be: the person cannot choose another one otherwise, and a
    username gives away far less than an email address does.
    """
    await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    mailbox = use_fake_email(monkeypatch)

    email = "name_holder@gmail.com"
    assert (
        await signup(
            unauthenticated_client, username="name_holder", email=email, password="a-password"
        )
    ).status_code == 200
    assert (await verify(unauthenticated_client, email, mailbox.code_for(email))).status_code == 200

    response = await signup(
        unauthenticated_client,
        username="name_holder",
        email="someone_else@gmail.com",
        password="another-password",
    )
    assert response.status_code == 409
    assert response.json()["message"] == "user with username: name_holder already exists"


async def test_signup_rejects_a_short_password_before_mailing_anything(
    client: TestClient,
    unauthenticated_client: TestClient,
    test_database: MongoDatabase,
    monkeypatch,
):
    await licensed_instance(client, test_database)
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)
    mailbox = use_fake_email(monkeypatch)

    response = await signup(
        unauthenticated_client, username="brief", email="brief@gmail.com", password="short"
    )
    assert response.status_code == 422
    assert mailbox.sent == []


async def test_auth_config_is_readable_without_a_session(
    unauthenticated_client: TestClient, monkeypatch
):
    """
    The client that needs this is the one that has never signed in.

    It reports which doors are open and nothing about who is behind them, so it
    sits outside both middlewares' private-route lists on purpose.
    """
    use_system_config(monkeypatch, signup_enabled=True, sso_enabled=False)

    response = unauthenticated_client.get("/api/v1/auth/config")
    assert response.status_code == 200
    assert response.json() == {"sso_enabled": False, "signup_enabled": True}
