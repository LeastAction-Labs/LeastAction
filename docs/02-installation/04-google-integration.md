# Google integration (OAuth + Drive Picker)

This guide covers the setup needed for the Gmail/Drive connectors and the "Choose files
or folders" Drive Picker in the **Connect a tool** dialog.

There are **two independent Google credentials** involved, and it's important not to confuse
them:

| Credential | GCP type | Used by | Secret? |
|---|---|---|---|
| **OAuth client** (ID + secret) | *OAuth 2.0 Client ID* (Web application) | Sign-in consent, token exchange & refresh | Secret — server-side only |
| **Picker API key** | *API key* | Booting the Google Picker widget in the browser | Not a secret; restrict by referrer |

The OAuth **client secret never leaves the backend** — the browser only ever receives short-lived
access tokens and the refresh token, and all token exchange/refresh happens in
[`connectors.py`](../../backend/src/core/api/routes/connectors.py). The Picker API key *is* sent to
the browser (that's how the widget works), so it must be locked down with an HTTP-referrer
restriction in the GCP console.

---

## How the flow works (so the config makes sense)

**OAuth (connect a Gmail/Drive account):**

1. User clicks **Connect with Google** in the Connect-a-tool dialog.
2. Frontend calls `GET /connectors/oauth/google/start` → backend builds the consent URL using
   the **client ID** + **redirect URI** and returns it.
3. Google shows consent, then redirects to the frontend popup route
   [`/public/google-callback`](../../frontend/src/routes/public/google-callback.tsx) with `?code`.
4. That popup POSTs the code to `POST /connectors/oauth/google/callback`; the backend adds the
   **client secret**, exchanges the code, and returns `{access_token, refresh_token, ...}`.
5. The dialog stores the tokens in the connection. At runtime the operators call
   `POST /connectors/oauth/google/token` to mint fresh access tokens from the refresh token —
   again, the client secret stays server-side.

**Picker (choose Drive files/folders):**

1. Frontend calls `GET /connectors/oauth/google/picker-config` → backend returns the **Picker API key**.
2. [`GoogleDrivePickerButton`](../../frontend/src/components/am/GoogleDrivePickerButton.tsx) boots
   the picker with that key + the connected account's live access token.

---

## Part 1 — Google Cloud Console setup

Do this once per install in the [Google Cloud Console](https://console.cloud.google.com/).

### 1. Create / pick a project
Top bar → project picker → **New Project** (or reuse an existing one). Note the project name.

### 2. Enable the required APIs
**APIs & Services → Library**, enable each:
- **Google Picker API** (required for the Drive picker)
- **Google Drive API** (Drive connector)
- **Gmail API** (Gmail connector)
- **Google Sheets API** and **Google Docs API** (agent Google tools — see Part 4)

### 3. Configure the OAuth consent screen
**APIs & Services → OAuth consent screen**:
- **User type**: *Internal* if everyone is in your Google Workspace org; otherwise *External*.
- Fill in app name, support email, developer contact.
- **Scopes**: you can leave these to be requested at runtime (the app requests them dynamically),
  but for External apps you should list the ones you use, e.g.:
  - `openid`, `email` (always requested — used to show "Connected as …")
  - `https://www.googleapis.com/auth/drive.readonly` (Drive connector + picker)
  - `https://www.googleapis.com/auth/gmail.modify` (or the Gmail scope your operators need)
  - `https://www.googleapis.com/auth/spreadsheets` (agent Google tools — read/write Sheets)
  - `https://www.googleapis.com/auth/documents` (agent Google tools — read/edit Docs)
- **External** apps start in *Testing* mode — add every connecting Google account under
  **Test users**, or **Publish** the app. In Testing mode refresh tokens can expire after 7 days.

### 4. Create the OAuth client ID (client ID + secret)
**APIs & Services → Credentials → Create credentials → OAuth client ID**:
- **Application type**: *Web application*.
- **Authorized redirect URIs** — add the callback URL **exactly**, this must match
  `GOOGLE_OAUTH_REDIRECT_URI` below character-for-character (a mismatch is the classic
  `redirect_uri_mismatch` error):
  - Local dev: `http://localhost:8080/public/google-callback`
  - Production: `https://your-domain.com/public/google-callback`
  - (Add both if you use both. The path is always `/public/google-callback`.)
- **Authorized JavaScript origins** — add your app origin(s):
  - `http://localhost:8080` and/or `https://your-domain.com`
- Create → copy the **Client ID** and **Client secret**. You'll paste these into the backend config.

### 5. Create the Picker API key
**APIs & Services → Credentials → Create credentials → API key**:
- Copy the key.
- Click **Edit** on the key and restrict it:
  - **Application restrictions → HTTP referrers (web sites)** → add your origins, e.g.
    `http://localhost:8080/*` and `https://your-domain.com/*`.
  - **API restrictions → Restrict key** → select **Google Picker API**.

---

## Part 2 — Where to paste the keys

The backend reads four values. Resolution order (see
[`config.py`](../../backend/src/core/am/config.py) and [`secrets.py`](../../backend/src/common/secrets.py)):

1. The `am:` section of `system.yml`, then
2. an **environment variable** of the same name, then
3. AWS Secrets Manager (only if `USE_AWS_SECRETS=true`).

| Variable | Value to paste | Notes |
|---|---|---|
| `GOOGLE_OAUTH_CLIENT_ID` | Client ID from step 4 | |
| `GOOGLE_OAUTH_CLIENT_SECRET` | Client secret from step 4 | **Secret** — never expose to the frontend |
| `GOOGLE_OAUTH_REDIRECT_URI` | The exact redirect URI from step 4, e.g. `http://localhost:8080/public/google-callback` | Must match the console entry exactly |
| `GOOGLE_PICKER_API_KEY` | API key from step 5 | Sent to the browser; keep it referrer-restricted |

Pick **one** of the following places to set them.

### Option A — Environment variables (recommended for local / Docker)

Add them to the **backend** service in
[`backend/docker-compose.yml`](../../backend/docker-compose.yml) (the `la-backend` /
`backend-image` service that serves the API — the same block that already lists `MONGO_URI`,
`REDIS_HOST`, etc.):

```yaml
    environment:
      - PYTHONUNBUFFERED=1
      - REDIS_HOST=redis
      - MONGO_URI=mongodb://mongodb:27017/LeastAction?replicaSet=rs0
      # ── Google integration ──────────────────────────────
      - GOOGLE_OAUTH_CLIENT_ID=${GOOGLE_OAUTH_CLIENT_ID}
      - GOOGLE_OAUTH_CLIENT_SECRET=${GOOGLE_OAUTH_CLIENT_SECRET}
      - GOOGLE_OAUTH_REDIRECT_URI=${GOOGLE_OAUTH_REDIRECT_URI}
      - GOOGLE_PICKER_API_KEY=${GOOGLE_PICKER_API_KEY}
```

Then put the actual values in your `.env` file at the repo root (this file is git-ignored — do
**not** commit real secrets):

```dotenv
GOOGLE_OAUTH_CLIENT_ID=1234567890-abcdef.apps.googleusercontent.com
GOOGLE_OAUTH_CLIENT_SECRET=GOCSPX-xxxxxxxxxxxxxxxxxxxx
GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8080/public/google-callback
GOOGLE_PICKER_API_KEY=AIzaSyXXXXXXXXXXXXXXXXXXXXXXXXXXXX
```

> For plain `npm run dev` (no Docker), export the same four variables in the shell that runs the
> backend before starting it.

### Option B — `system.yml`

Add an `am:` section (or extend the existing one):

```yaml
am:
  google_oauth_client_id: "1234567890-abcdef.apps.googleusercontent.com"
  google_oauth_client_secret: "GOCSPX-xxxxxxxxxxxxxxxxxxxx"
  google_oauth_redirect_uri: "http://localhost:8080/public/google-callback"
  google_picker_api_key: "AIzaSyXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
```

Because `system.yml` is usually committed, prefer **Option A** for the secret values and only use
`system.yml` for non-secret ones if you want to split them.

### Option C — AWS Secrets Manager (production)

Set `USE_AWS_SECRETS=true` and store the four keys (same names) in the secret named by
`AWS_SECRETS_NAME` (default `leastaction/dev`). The backend reads them via `get_secret`.

---

## Part 3 — Verify

1. Restart the backend so it picks up the new config (`docker compose up -d --force-recreate <backend service>`).
2. Health check — each endpoint returns **503** with a clear message if a value is missing:
   - `GET /connectors/oauth/google/start` → 503 `Google OAuth is not configured…` if the client
     ID/secret are missing, or `GOOGLE_OAUTH_REDIRECT_URI is not configured.`
   - `GET /connectors/oauth/google/picker-config` → 503 `Google Picker is not configured…` if the
     API key is missing.
3. In the UI: **Connect a tool → Gmail/Drive → Connect with Google**. You should get the consent
   popup, then "Connected as &lt;email&gt;".
4. Open the Drive picker via **Choose files or folders** — it should list your Drive.

---

## Part 4 — Agent access to Google (Drive, Sheets, Docs tools)

Agents can use Google Drive, Sheets and Docs as tools — e.g. "update
the tracker sheet from today's standup notes" or "what changed in this folder since Monday?".

**There is no separate Google connection.** The backend mints an access token from the
refresh token the team's **Google Drive** connection already stores, and sends it as the Bearer
token to Google's REST APIs (Drive v3, Sheets v4, Docs v1) ([`google_workspace.py`](../../backend/src/core/am/celery/engine/google_workspace.py)). The
connection stamped with the agent's team is used; otherwise the newest Drive connection you can see.

Setup:

1. Part 1 steps 2–3 above: enable the Sheets and Docs APIs and add the two agent scopes. (No
   Developer Preview needed — Google's MCP servers are not used.)
2. **Settings → Connectors → Google Drive** — connect it, or **reconnect** an existing one once so
   the consent screen grants the new Sheets/Docs scopes (tokens from before the change can't write
   Sheets).
3. In the agent editor, open **Tool permissions** and tick the Google tools the agent needs. Toggle
   **Requires approval** on a write tool (e.g. `gsheets__update_values`) to get an Approve/Reject
   card in chat before each write; leave it off to write directly.

| Tool | What it does |
|---|---|
| `gdrive__search_files`, `gdrive__list_recent_files`, `gdrive__get_file_metadata`, `gdrive__read_file_content` | Find and read Drive files (Drive API) |
| `gdrive__create_file`, `gdrive__copy_file` | Create a file / copy one (e.g. from a template) — Drive writes are limited to files the app creates (`drive.file`) |
| `gdrive__doc_changes` | Local tool: diff of a Google Doc since a date + who edited it (Drive revisions) |
| `gdocs__read_doc`, `gdocs__update_doc` | Read / edit Docs (Docs API) |
| `gsheets__get_spreadsheet`, `gsheets__get_values`, `gsheets__update_values`, `gsheets__update_formulas`, `gsheets__insert_dimension` | Read / write Sheets (Sheets API) |

### Drive triggers (new / changed files → agent)

The Google Drive connector can start an agent when files in its picked folders are **added or
changed**, like Gmail's "After each sync" rules. Set rules in the Connect dialog: pick a **File
type** (Any / Doc / Sheet / Slides / PDF / Word), **When** (New or changed / New / Changed) and an
optional **Name contains** phrase → *Send to agent*. Every field that is set must match; leave them
all on Any / blank to send every file. The agent's skill decides what to do (summarize, post to
Slack, update a sheet…).

- Each sync remembers every file's `modifiedTime`. Unchanged files are skipped (not re-embedded);
  new/changed ones are re-ingested and handed to the rules. **The first sync is a baseline** — it
  imports what is already there without firing any rule.
- *Name contains* is a case-insensitive check against the **file name** (file *content* isn't
  matched — let the agent read the file and decide). The first matching rule wins.
- Under the hood a rule is saved as the card tags it needs, e.g. `type-doc + drive-new + standup`
  (tags: `drive-new` / `drive-changed`, `folder-<name>`, `type-doc/sheet/slides/pdf/word/text`).
- Google Sheets and Slides are now synced too (Sheets as CSV of the first tab, Slides as text).
- Rules are set when connecting. To watch another folder with different rules, add another Drive
  connection. Set the schedule shorter than the 6-hour default (e.g. every 15–30 min) for timely
  triggers.

Only servers an agent actually has a tool granted from are contacted. Scheduled syncs (the Drive
and Gmail connectors) are unchanged — the Google tools only run when an agent calls them.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `redirect_uri_mismatch` | The redirect URI in the console (step 4) doesn't match `GOOGLE_OAUTH_REDIRECT_URI` **exactly** (scheme, host, port, path, trailing slash). |
| 503 "Google OAuth is not configured" | `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` not set or backend not restarted. |
| 503 "Google Picker is not configured" | `GOOGLE_PICKER_API_KEY` not set. |
| "Google did not return a refresh token" | The account previously consented. Remove access at [myaccount.google.com/permissions](https://myaccount.google.com/permissions) and reconnect. |
| Picker opens but is empty / "The API developer key is invalid" | Picker API key wrong, Picker API not enabled, or the referrer restriction blocks your origin. |
| Agent tool says "Google is not connected for this team" | No Google Drive connection visible to the caller — connect one in Settings → Connectors. |
| Sheets write returns 403 / insufficient scopes | The Drive connection predates the Sheets scope — reconnect it. |
| Google tool returns `Google API error 403: … has not been used in project … or it is disabled` | Enable that API (Sheets / Docs) in the Cloud project — the message links to it. |
| Google tool returns `403 … insufficient authentication scopes` | Reconnect Google Drive so the token gets the Sheets/Docs scopes. |
| Popup blocked | Allow popups for the app origin. |
| Consent shows "app isn't verified" / refresh token dies after ~7 days | External app still in *Testing*. Add the account under **Test users** or publish the consent screen. |
