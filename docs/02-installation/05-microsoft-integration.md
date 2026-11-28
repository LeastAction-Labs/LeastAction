# Microsoft integration (OAuth + OneDrive File Picker)

This guide covers the setup needed for Microsoft connectors — the **OneDrive knowledge
connector** (imports files into a searchable Qdrant knowledge base, like the Drive
connector) and the **OneDrive storage connector** (a team's document storage backend,
replacing S3) — plus the File Picker in the "Connect a tool" dialog.

Both connectors, and any future Microsoft connector, share **one Azure AD app
registration** and one generic set of backend routes
(`GET/POST /connectors/oauth/{provider}/{start,callback,token}` in
[`connectors.py`](../../backend/src/core/api/routes/connectors.py), driven by the provider
table in [`oauth/constants.py`](../../backend/src/core/am/connectors/oauth/constants.py) — the
same routes Google uses, just parameterized by `provider`). The **client secret never
leaves the backend** — the browser only ever receives short-lived access tokens and the
refresh token.

---

## How the flow works (so the config makes sense)

**OAuth (connect a Microsoft account, either connector):**

1. User clicks **Connect with Microsoft** in the Connect-a-tool dialog.
2. Frontend calls `GET /connectors/oauth/microsoft/start` → backend builds the consent URL
   using the **client ID** + **redirect URI** and returns it.
3. Microsoft shows consent, then redirects to the frontend popup route
   [`/public/ms-callback`](../../frontend/src/routes/public/ms-callback.tsx) with `?code`.
4. That popup POSTs the code to `POST /connectors/oauth/microsoft/callback`; the backend
   adds the **client secret**, exchanges the code, and returns
   `{access_token, refresh_token, token_expiry, email}`.
5. The dialog stores the tokens in the connection. At runtime the connector calls
   `POST /connectors/oauth/microsoft/token` to mint fresh access tokens from the refresh
   token — again, the client secret stays server-side.

**Picker (choose OneDrive files/folders, knowledge connector only):**

The [OneDrive File Picker v8](https://learn.microsoft.com/en-us/onedrive/developer/controls/file-pickers/)
is a hosted page (not a JS widget like Google's), opened in a popup and driven over
`postMessage`. It authenticates against a **SharePoint-audience token**, not Graph, so:

1. [`OneDriveFilePickerButton`](../../frontend/src/components/am/OneDriveFilePickerButton.tsx)
   mints a Graph token via `/connectors/oauth/microsoft/token` and calls Graph's `/me/drive`
   to discover the account's OneDrive/SharePoint site origin and whether it's a personal
   (consumer) or work/school account (`driveType`).
2. It opens the picker page — `{site origin}/_layouts/15/FilePicker.aspx` for work/school
   accounts, or the fixed `https://onedrive.live.com/picker` for personal accounts —
   passing a token minted for that specific audience: `resource={site origin}` for
   work/school, or `personal=true` for personal accounts (a fixed `OneDrive.ReadOnly` scope
   against the `consumers` authority). See
   [`oneDrivePicker.ts`](../../frontend/src/components/am/oneDrivePicker.ts) and
   `refresh_tokens()` in `oauth_providers.py`.
3. The picker's `authenticate` command may re-request tokens mid-session; the button mints
   those on demand too, from the same stored refresh token — no extra consent needed, since
   one consent grant covers every API permission configured on the app (Graph *and*
   SharePoint), even though each individual access token stays single-resource.
4. Picked items come back as `{driveId}:{itemId}` pairs, comma-separated — the shape the
   OneDrive knowledge operator parses (Graph addresses an item by both its drive and item id).

---

## Part 1 — Azure AD app registration

Do this once per install in the [Azure Portal](https://portal.azure.com/) → **Microsoft
Entra ID → App registrations**.

### 1. Register the app
**New registration**:
- **Name**: anything recognizable, e.g. "LeastAction".
- **Supported account types**: any option works — the app's token endpoint is templated as
  `common` in code, which accepts both work/school and personal accounts regardless of what
  you pick here; this setting mainly affects the consent screen's wording.
- Leave **Redirect URI** blank here — set it in step 2 as a *Single-page application*, which
  is what the picker's in-browser token requests need.

### 2. Add the redirect URI (as a SPA platform)
**Authentication → Add a platform → Single-page application**:
- Add the callback URL **exactly** — this must match `MICROSOFT_OAUTH_REDIRECT_URI` below
  character-for-character (a mismatch is the classic `redirect_uri_mismatch` error):
  - Local dev: `http://localhost:8080/public/ms-callback`
  - Production: `https://your-domain.com/public/ms-callback`
- Under **Implicit grant and hybrid flows**, leave both boxes unchecked — the backend uses
  the standard authorization-code flow, not implicit.

### 3. Create a client secret
**Certificates & secrets → New client secret** — copy the **value** immediately (it's shown
once). This is `MICROSOFT_OAUTH_CLIENT_SECRET` below.

### 4. Add API permissions
**API permissions → Add a permission**, all as **Delegated permissions**:
- **Microsoft Graph**: `User.Read`, `Files.ReadWrite`, `Sites.Read.All`
- **SharePoint**: `AllSites.Read`, `MyFiles.Read` (search "SharePoint" in the resource
  picker — these back the File Picker v8 page, which authenticates against SharePoint, not
  Graph; needed only if you'll use the OneDrive knowledge connector's picker)

If your tenant requires admin consent for these scopes, click **Grant admin consent** here —
otherwise each connecting user consents individually on first connect.

### 5. Copy the IDs
**Overview** page: copy the **Application (client) ID** → that's `MICROSOFT_OAUTH_CLIENT_ID`
below.

---

## Part 2 — Where to paste the keys

The backend reads three values, resolved the same way as the Google ones (see
[`config.py`](../../backend/src/core/am/config.py) and [`secrets.py`](../../backend/src/common/secrets.py)):

1. The `am:` section of `system.yml`, then
2. an **environment variable** of the same name, then
3. AWS Secrets Manager (only if `USE_AWS_SECRETS=true`).

| Variable | Value to paste | Notes |
|---|---|---|
| `MICROSOFT_OAUTH_CLIENT_ID` | Application (client) ID from step 5 | |
| `MICROSOFT_OAUTH_CLIENT_SECRET` | Client secret value from step 3 | **Secret** — never expose to the frontend |
| `MICROSOFT_OAUTH_REDIRECT_URI` | The exact redirect URI from step 2, e.g. `http://localhost:8080/public/ms-callback` | Must match the app registration exactly |

There's no tenant variable to set — `oauth_providers.py`'s `microsoft` provider row
templates the authority as `common` (both account types) for the normal OAuth flow, and the
picker separately swaps to `consumers` on its own for personal accounts. Nothing to
configure either way.

### Option A — Environment variables (recommended for local / Docker)

`docker-compose.yml`'s shared backend env (`x-backend-env`) already passes these through:

```yaml
  MICROSOFT_OAUTH_CLIENT_ID: ${MICROSOFT_OAUTH_CLIENT_ID:-}
  MICROSOFT_OAUTH_CLIENT_SECRET: ${MICROSOFT_OAUTH_CLIENT_SECRET:-}
  MICROSOFT_OAUTH_REDIRECT_URI: ${MICROSOFT_OAUTH_REDIRECT_URI:-}
```

Put the actual values in your `.env` file at the repo root (git-ignored — do **not** commit
real secrets):

```dotenv
MICROSOFT_OAUTH_CLIENT_ID=00000000-0000-0000-0000-000000000000
MICROSOFT_OAUTH_CLIENT_SECRET=your-client-secret-value
MICROSOFT_OAUTH_REDIRECT_URI=http://localhost:8080/public/ms-callback
```

### Option B — `system.yml`

```yaml
am:
  microsoft_oauth_client_id: "00000000-0000-0000-0000-000000000000"
  microsoft_oauth_client_secret: "your-client-secret-value"
  microsoft_oauth_redirect_uri: "http://localhost:8080/public/ms-callback"
```

Because `system.yml` is usually committed, prefer **Option A** for the secret value.

### Option C — AWS Secrets Manager (production)

Set `USE_AWS_SECRETS=true` and store the three keys (same names) in the secret named by
`AWS_SECRETS_NAME` (default `leastaction/dev`).

---

## Part 3 — Verify

1. Restart the backend so it picks up the new config
   (`docker compose up -d --force-recreate backend`).
2. Health check — the OAuth endpoints return **503** with a clear message if a value is
   missing: `GET /connectors/oauth/microsoft/start` → 503 `Microsoft OAuth is not
   configured…` if the client ID/secret are missing, or `MICROSOFT_OAUTH_REDIRECT_URI is
   not configured.`
3. In the UI: **Connect a tool → OneDrive (or OneDrive (Document Storage)) → Connect with
   Microsoft**. You should get the consent popup, then "Connected as &lt;email&gt;".
4. For the knowledge connector: open the picker via **Choose files or folders** — it should
   list your OneDrive.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `redirect_uri_mismatch` | The redirect URI in the app registration (Part 1, step 2) doesn't match `MICROSOFT_OAUTH_REDIRECT_URI` **exactly** (scheme, host, port, path, trailing slash), or it wasn't added as a *Single-page application* platform. |
| 503 "Microsoft OAuth is not configured" | `MICROSOFT_OAUTH_CLIENT_ID` / `MICROSOFT_OAUTH_CLIENT_SECRET` not set or backend not restarted. |
| "Microsoft did not return a refresh token" | The account previously consented without `offline_access`, or consent was revoked oddly. Remove access at [myaccount.microsoft.com/consents](https://myaccount.microsoft.com/consents) and reconnect. |
| Picker popup opens but errors on load | Delegated **SharePoint** permissions (`AllSites.Read`, `MyFiles.Read`) weren't added/consented in Part 1, step 4 — the picker page authenticates against SharePoint, not Graph, so a Graph-only consent isn't enough. |
| `AADSTS70011 ... scope ... is not valid` mentioning `.default` | A resource's `.default` scope can never be combined with another scope in the same request — this is handled automatically in `refresh_tokens()`, so if you see this, check you haven't customized that function. |
| Popup blocked | Allow popups for the app origin (needed for both the OAuth consent popup and the picker popup). |
