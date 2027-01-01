from __future__ import annotations
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from fastapi import HTTPException
import httpx

from src.core.am.config import AMConfig
from src.core.am.connectors.oauth.constants import PROVIDERS
from src.core.am.connectors.oauth.schema import OAuthError, OAuthProvider


class ConnectorOAuthService:
    def __init__(self) -> None:
        self.am_config = AMConfig()
        self.providers = PROVIDERS

    def get_provider(self, key: str) -> OAuthProvider:
        p = PROVIDERS.get((key or "").strip().lower())
        if not p:
            raise OAuthError(
                f"Unknown OAuth provider '{key}' (known: {', '.join(sorted(PROVIDERS))})."
            )
        return p

    def client_id(self, p: OAuthProvider) -> str:
        return getattr(self.am_config, f"{p.config_prefix}_client_id", "") or ""

    def client_secret(self, p: OAuthProvider) -> str:
        return getattr(self.am_config, f"{p.config_prefix}_client_secret", "") or ""

    def redirect_uri(self, p: OAuthProvider) -> str:
        return getattr(self.am_config, f"{p.config_prefix}_redirect_uri", "") or ""

    def require_app(self, p: OAuthProvider) -> None:
        """Raise if this install has no OAuth app configured for the provider."""
        if not self.client_id(p) or not self.client_secret(p):
            raise OAuthError(
                f"{p.display_name} OAuth is not configured on this install "
                f"(set {p.env_prefix}_CLIENT_ID / {p.env_prefix}_CLIENT_SECRET)."
            )

    def consent_url(self, p: OAuthProvider, scopes: str, state: str) -> str:
        """The provider's consent URL for the given space/comma-separated ``scopes``."""
        scope_list = [s for s in (scopes or "").replace(",", " ").split() if s]
        for s in p.default_scopes:  # always request identity so we can show "Connected as <email>"
            if s not in scope_list:
                scope_list.append(s)
        params = {
            "client_id": self.client_id(p),
            "redirect_uri": self.redirect_uri(p),
            "response_type": "code",
            "scope": " ".join(scope_list),
            **p.extra_auth_params,
            "state": state,
        }
        return f"{p.auth_url}?{urlencode(params)}"

    def _expiry(self, tok: dict) -> str:
        seconds = int(tok.get("expires_in", 3600))
        return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()

    async def _post_token(
        self, p: OAuthProvider, data: dict, what: str, token_url: str | None = None
    ) -> dict:
        async with httpx.AsyncClient(timeout=20) as c:
            resp = await c.post(token_url or p.token_url, data=data)
        if resp.status_code != 200:
            raise OAuthError(
                f"{p.display_name} token {what} failed: {resp.status_code} {resp.text[:200]}"
            )
        return resp.json()

    async def exchange_code(
        self, p: OAuthProvider, code: str, fallback_redirect_uri: str = ""
    ) -> dict:
        """Trade an auth ``code`` for ``{access_token, refresh_token, token_expiry, email}``."""
        tok = await self._post_token(
            p,
            {
                "code": code,
                "client_id": self.client_id(p),
                "client_secret": self.client_secret(p),
                # Must match the redirect_uri used at consent (which comes from the install
                # config), so prefer that — a mismatch is the classic redirect_uri_mismatch.
                "redirect_uri": self.redirect_uri(p) or fallback_redirect_uri,
                "grant_type": "authorization_code",
            },
            "exchange",
        )
        refresh_token = tok.get("refresh_token")
        access_token = tok.get("access_token")
        if not refresh_token:
            # Providers only return a refresh token on first consent; the extra_auth_params
            # above force it, but guard anyway so the user gets a clear message instead of a
            # silent connection that can't refresh later.
            raise OAuthError(
                f"{p.display_name} did not return a refresh token. Remove this app's access "
                f"at {p.reconsent_url} and reconnect."
            )
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_expiry": self._expiry(tok),
            "email": await self._fetch_email(p, access_token) if access_token else "",
        }

    async def refresh_tokens(
        self,
        p: OAuthProvider,
        refresh_token: str,
        *,
        resource: str | None = None,
        personal: bool = False,
    ) -> dict:
        """Mint a fresh access token from a stored ``refresh_token``.

        ``resource``/``personal`` are a Microsoft-only escape hatch for the OneDrive File
        Picker v8, which authenticates against a different audience than ``p.refresh_scope``
        covers: a SharePoint site (work/school accounts, via ``resource``) or a fixed
        "OneDrive.ReadOnly" scope against the ``consumers`` authority (personal accounts). Both
        are still covered by the one consent grant from ``consent_url`` — Azure AD records
        consent per app, not per individual token request. Ignored for every other provider.
        Note: a resource's ``.default`` scope can never be combined with any other scope value
        in the same request (AADSTS70011), which is why the branches below never mix them.
        See docs/02-installation/05-microsoft-integration.md.

        Returns ``{access_token, token_expiry}``; the client secret never leaves the backend.
        """
        if not refresh_token:
            raise OAuthError("refresh_token required")
        token_url = p.token_url
        scope = p.refresh_scope or None
        if p.key == "microsoft" and (resource or personal):
            if personal:
                token_url = token_url.replace("/common/", "/consumers/")
                scope = "OneDrive.ReadOnly"
            else:
                resource = resource.rstrip("/") if resource else "https://graph.microsoft.com"
                scope = (
                    f"{resource}/.default" if resource != "https://graph.microsoft.com" else scope
                )
        data = {
            "client_id": self.client_id(p),
            "client_secret": self.client_secret(p),
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        if scope:
            data["scope"] = scope
        tok = await self._post_token(p, data, "refresh", token_url)
        return {"access_token": tok.get("access_token"), "token_expiry": self._expiry(tok)}

    async def _fetch_email(self, p: OAuthProvider, access_token: str) -> str:
        """Best-effort "Connected as <email>" lookup — never fails the connect flow."""
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                ui = await c.get(
                    p.userinfo_url, headers={"Authorization": f"Bearer {access_token}"}
                )
            if ui.status_code == 200:
                j = ui.json()
                for f in p.userinfo_email_fields:
                    if j.get(f):
                        return str(j[f])
        except Exception:
            pass
        return ""

    def _oauth_ctx(self, provider: str):
        """Authenticated caller + config + the provider's row, or the right HTTP error."""
        try:
            p = self.get_provider(provider)
        except OAuthError as e:
            raise HTTPException(status_code=404, detail=str(e))
        try:
            self.require_app(p)
        except OAuthError as e:
            raise HTTPException(status_code=503, detail=str(e))
        return p

    def get_picker_key(self):
        picker_key = self.am_config.google_picker_api_key
        if not picker_key:
            raise HTTPException(
                status_code=503,
                detail="Google Picker is not configured on this install (set GOOGLE_PICKER_API_KEY "
                "to a GCP API key with the Picker API enabled).",
            )
        return picker_key


from fastapi import Request


def get_connector_oauth_service(request: Request) -> ConnectorOAuthService:
    return request.app.state.connector_oauth_service
