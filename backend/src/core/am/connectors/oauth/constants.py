from src.core.am.connectors.oauth.schema import OAuthProvider


PROVIDERS: dict[str, OAuthProvider] = {
    "google": OAuthProvider(
        key="google",
        display_name="Google",
        auth_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        userinfo_url="https://openidconnect.googleapis.com/v1/userinfo",
        userinfo_email_fields=("email",),
        env_prefix="GOOGLE_OAUTH",
        config_prefix="google_oauth",
        reconsent_url="myaccount.google.com/permissions",
        default_scopes=("openid", "email"),
        # access_type=offline + prompt=consent force a refresh token on every consent
        extra_auth_params={
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
        },
    ),
    "microsoft": OAuthProvider(
        key="microsoft",
        display_name="Microsoft",
        auth_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",
        userinfo_url="https://graph.microsoft.com/v1.0/me",
        userinfo_email_fields=("mail", "userPrincipalName"),
        env_prefix="MICROSOFT_OAUTH",
        config_prefix="microsoft_oauth",
        reconsent_url="myaccount.microsoft.com/consents",
        # Microsoft's equivalent of Google's access_type=offline is a scope
        default_scopes=("openid", "email", "offline_access"),
        extra_auth_params={"response_mode": "query"},
        refresh_scope="Files.ReadWrite offline_access",
    ),
}
