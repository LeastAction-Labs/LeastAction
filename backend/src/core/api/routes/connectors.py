# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Connectors API — the "Connect a tool" flow, fully data-driven from operators.

A connector is any ``operator`` whose ``connection`` template carries a ``_connector``
block; the friendly form is rendered from that template (no per-tool AM code). Connect
saves a ``connection.<type>`` in ``<team>/Connections`` and a scheduled sync ``task`` in
``<team>/Automations``; "Sync now" runs that task (the single execution path), and its
run output/log is the feedback. Acts as the calling user.
"""

import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.session_context import get_session_id
from src.core.am.connectors.api_request import ConnectorConnectRequest
from src.core.am.connectors.oauth.api_request import OAuthCallbackRequest, OAuthTokenRequest
from src.core.am.connectors.oauth.schema import OAuthError
from src.core.am.connectors.oauth.service import ConnectorOAuthService, get_connector_oauth_service
from src.core.am.connectors.service import ConnectorService, get_connector_service

connectors_router = APIRouter()

_OP_PROJECTION = ["name", "connection", "category"]  # laui + item_type are always returned


@connectors_router.get("/connectors")
async def list_connectors(
    connector_service: ConnectorService = Depends(get_connector_service),
) -> dict:
    """Every connector operator + its form (rendered from the operator's ``connection``)."""
    return {"connectors": await connector_service.get_connectors(), "session_id": get_session_id()}


@connectors_router.post("/connectors/connect")
async def connect_connector(
    request: ConnectorConnectRequest,
    connector_service: ConnectorService = Depends(get_connector_service),
) -> dict:
    """Save a connection.<type> in <team>/Connections + a scheduled sync task in
    <team>/Automations (operator + connection + cron). Returns {connection_laui, task_laui}."""
    out = await connector_service.connect_connector(request)
    return {**out, "session_id": get_session_id()}


class ConnectorRunRequest(BaseModel):
    connection_laui: PydanticObjectId


@connectors_router.post("/connectors/run")
async def run_connector(
    body: ConnectorRunRequest, connector_service: ConnectorService = Depends(get_connector_service)
) -> dict:
    """ "Sync now" — run the connection's existing sync task ad-hoc (the single execution path)."""
    return await connector_service.run_connector(body.connection_laui)


@connectors_router.get("/connectors/status")
async def connector_status(
    connection_laui: PydanticObjectId,
    connector_service: ConnectorService = Depends(get_connector_service),
) -> dict:
    """The connection's sync-task state + last run output (the "Sync now" feedback)."""
    return await connector_service.get_connector_status(connection_laui)


# ---------------------------------------------------------------------------
# OAuth — one shared install-level app per provider (client id/secret in AMConfig),
# one route triplet for all of them. The connector wizard's "Connect with <provider>"
# button opens the consent URL from ``/start``; the provider redirects to the frontend
# callback popup, which POSTs the code to ``/callback``; we exchange it (client secret
# stays here) and return the tokens, which the still-open Connect dialog drops into the
# connection ``content`` under the oauth field as a JSON blob. At runtime the operators
# + actions hold only the refresh token; they mint a live access token via ``/token`` so
# the client secret never leaves the backend.
#
# Everything provider-specific (endpoint URLs, config property names, vendor query
# params) is data in ``am/connectors/oauth_providers.py`` — a new provider is a row
# there, not new routes.
# ---------------------------------------------------------------------------


@connectors_router.get("/connectors/oauth/google/picker-config")
async def google_picker_config(
    connector_oauth_service: ConnectorOAuthService = Depends(get_connector_oauth_service),
) -> dict:
    """The API key the frontend needs to boot the Google Picker widget (drive_picker
    fields). Not a secret in the OAuth-client sense — it's used client-side and should
    be referrer-restricted in the GCP console — but kept install-configured like the
    rest of the Google settings."""
    google_picker_api_key = connector_oauth_service.get_picker_key()
    return {"api_key": google_picker_api_key, "session_id": get_session_id()}


@connectors_router.get("/connectors/oauth/{provider}/start")
async def oauth_start(
    provider: str,
    scopes: str = "",
    state: str = "",
    connector_oauth_service: ConnectorOAuthService = Depends(get_connector_oauth_service),
) -> dict:
    """Build the provider's consent URL for the given space/comma-separated ``scopes``.
    Returns ``{auth_url, state}``; the frontend opens it in a popup and validates the
    echoed ``state`` on the callback (CSRF). The provider's own row adds whatever it
    needs to guarantee a refresh token (Google: ``access_type=offline`` +
    ``prompt=consent``; Microsoft: the ``offline_access`` scope)."""
    p = connector_oauth_service._oauth_ctx(provider)
    if not connector_oauth_service.redirect_uri(p):
        raise HTTPException(
            status_code=503, detail=f"{p.env_prefix}_REDIRECT_URI is not configured."
        )
    state = state or secrets.token_urlsafe(24)
    return {
        "auth_url": connector_oauth_service.consent_url(p, scopes, state),
        "state": state,
        "session_id": get_session_id(),
    }


@connectors_router.post("/connectors/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    body: OAuthCallbackRequest,
    connector_oauth_service: ConnectorOAuthService = Depends(get_connector_oauth_service),
) -> dict:
    """Exchange an auth ``code`` for tokens (client secret added server-side). Returns
    ``{access_token, refresh_token, token_expiry, email}`` for the Connect dialog to store
    in the connection. The refresh token is what the operators persist + reuse."""
    p = connector_oauth_service._oauth_ctx(provider)
    try:
        tokens = await connector_oauth_service.exchange_code(p, body.code, body.redirect_uri or "")
    except OAuthError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {**tokens, "session_id": get_session_id()}


@connectors_router.post("/connectors/oauth/{provider}/token")
async def oauth_token(
    provider: str,
    body: OAuthTokenRequest,
    connector_oauth_service: ConnectorOAuthService = Depends(get_connector_oauth_service),
) -> dict:
    """Mint a fresh access token from a stored ``refresh_token`` (client secret added
    server-side). The Gmail/Drive/OneDrive operators + actions call this at runtime so they
    never hold the client secret. Returns ``{access_token, token_expiry}``."""
    p = connector_oauth_service._oauth_ctx(provider)
    if not body.refresh_token:
        raise HTTPException(status_code=400, detail="refresh_token required")
    try:
        tokens = await connector_oauth_service.refresh_tokens(
            p,
            body.refresh_token,
            resource=body.resource,
            personal=body.personal,
        )
    except OAuthError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {**tokens, "session_id": get_session_id()}
