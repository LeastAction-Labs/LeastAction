from __future__ import annotations


from dataclasses import dataclass, field


class OAuthError(RuntimeError):
    """A provider call failed, or the install isn't configured for that provider."""


@dataclass(frozen=True)
class OAuthProvider:
    key: str  # url segment: /connectors/oauth/<key>/…
    display_name: str  # used verbatim in user-facing error messages
    auth_url: str
    token_url: str
    userinfo_url: str
    # userinfo response fields to try, in order, when reading "Connected as <email>"
    userinfo_email_fields: tuple[str, ...]
    env_prefix: str  # e.g. GOOGLE_OAUTH -> GOOGLE_OAUTH_CLIENT_ID / …_SECRET / …_REDIRECT_URI
    config_prefix: str  # AMConfig property prefix, e.g. google_oauth -> cfg.google_oauth_client_id
    # where the user revokes access when the provider withholds a refresh token
    reconsent_url: str
    default_scopes: tuple[str, ...] = ()  # always requested, on top of what the caller asks for
    extra_auth_params: dict[str, str] = field(default_factory=dict)  # consent-URL only
    refresh_scope: str = ""  # sent as ``scope`` on refresh when non-empty
