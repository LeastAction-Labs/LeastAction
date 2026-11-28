from pydantic import BaseModel


class OAuthCallbackRequest(BaseModel):
    code: str
    redirect_uri: str | None = None


class OAuthTokenRequest(BaseModel):
    refresh_token: str
    # Microsoft-only escape hatch for the OneDrive File Picker v8, which authenticates
    # against a different audience than the provider's normal scope: a SharePoint site
    # (work/school accounts — pass its origin here) or a fixed scope against the
    # `consumers` authority (personal accounts — set `personal` instead). Ignored for
    # every other provider and every other caller (the Gmail/Drive/OneDrive operators
    # never set these). See oauth_providers.refresh_tokens and
    # docs/02-installation/05-microsoft-integration.md.
    resource: str | None = None
    personal: bool = False
