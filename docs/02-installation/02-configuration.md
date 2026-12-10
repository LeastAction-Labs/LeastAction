# Configuration

Two layers of configuration: **deployment** (the `.env` file in the repo root) and **platform** (`config/system.yml`). Platform-level secrets come from the environment (optionally AWS Secrets Manager); connection credentials are handled per-operator.

## Deployment configuration — `.env`

One file for both install paths. In the repo root, next to `docker-compose.yml`:

```bash
cp .env.example .env
```

`docker compose` reads it automatically, and `blue-green-run.sh` reads it too (then `deploy/.env`, if an older install has one; its values win). Everything works with no `.env` at all. Common knobs:

| Knob | Purpose |
|---|---|
| `CLAUDE_API_KEY` | Anthropic API key for the AI chat and the agents (see the table below) |
| `ROOT_EMAIL` / `ROOT_USERNAME` / `ROOT_PASSWORD` | the first admin login |
| `APP_PUBLIC_URL` | external base URL |
| `LEASTACTION_HTTP_PORT`, `LEASTACTION_KEYCLOAK_PORT` | blue-green only: host ports (default 8080, 8082) |
| `LEASTACTION_IMAGE_REPO` | blue-green only: which images to pull (`leastactionlabs/leastaction`) |
| drain / health timeouts | blue-green only: `LEASTACTION_DRAIN_TIMEOUT`, `LEASTACTION_DRAIN_HARD_KILL`, `LEASTACTION_HEALTH_TIMEOUT` |

See [`.env.example`](../../.env.example) for the full list with comments.

## Platform configuration — `config/system.yml`

`system.yml` is the infrastructure config (not part of the user-facing parameter config hierarchy). It controls:

- **Operator ↔ connection mappings** and whether they're enforced — `enforce_connection_operator_mapping: true` validates operator/connection subtype pairs at task creation.
- **Worker settings** and **scheduler** behavior.

> The user-facing **config hierarchy** (System → Workflow → Task parameters, retries, SLA, defaults) is a different thing — see the [Config concept](/path?laui=getting-started-04-concepts-05-config&itemtype=doc.file&itemname=Config).

## Secrets

There are two separate concerns:

**Platform secrets** (root password, the LLM/Claude API key, infra credentials) resolve through
`backend/src/common/secrets.py:get_secret()` — environment first, then AWS Secrets Manager when
`USE_AWS_SECRETS=true` (with `AWS_SECRETS_NAME` / `AWS_REGION`). Set these in `.env` or the
environment; they are read at startup and never sent to the browser.

**Connection credentials** are **not** templated. LeastAction passes connection field values to the
operator exactly as stored — it does **not** expand `${...}` placeholders. So secret handling depends
on the operator: prefer IAM roles / managed identities (no credential in the connection), or an
operator that accepts a cloud-native secret reference (e.g. `AWSRedshiftDataExecuteSQL`'s `secret_arn`,
resolved by the AWS SDK). For operators that read fields directly (e.g. `PostgresqlExecuteSQL`), store
the real value and protect the connection with catalog permissions. Full detail in the
[Connection concept → How secrets actually work](/path?laui=getting-started-04-concepts-02-connection&itemtype=doc.file&itemname=Connection).

## AI providers

The AI generation layer is itself a catalog `chat`/`agent` item pointing at a `connection` that holds your provider API key and model — no provider is hard-coded. See [AI overview](/path?laui=getting-started-06-ai-01-overview&itemtype=doc.file&itemname=Overview).

Setup reads these from the root `.env` (see `.env.example`) for Data Desk and its connectors:

| Variable | Purpose |
|---|---|
| `CLAUDE_API_KEY` | Fills the `ClaudeApi` connection the Data Desk agents run on. Setup only fills an empty field, so a key pasted in the UI survives a re-run. |
| `BOOK_GITHUB_TOKEN`, `BOOK_REPO_URL`, `BOOK_DIR` | Access to the full Book (private; Chapter 14 ships). See [Skill Master and the Book](/path?laui=getting-started-06-ai-08-skill-master-and-the-book&itemtype=doc.file&itemname=Skill%20Master%20And%20The%20Book). |
| `GOOGLE_OAUTH_*`, `GOOGLE_PICKER_API_KEY` | Gmail and Google Drive connectors. See [Google integration](/path?laui=getting-started-02-installation-04-google-integration&itemtype=doc.file&itemname=Google%20Integration). |
| `MICROSOFT_OAUTH_*` | OneDrive connectors. See [Microsoft integration](/path?laui=getting-started-02-installation-05-microsoft-integration&itemtype=doc.file&itemname=Microsoft%20Integration). |
| `MASTER_KEY` | Encrypts stored connection secrets. Leave it unset and `key-init` generates one into the keys volume on first install. Never change it once connections are saved, and back up the keys volume with the database: a new key cannot read secrets saved with the old one. |

## Optional item packs

Setup loads the core operators, actions and payloads on every start. Larger groups are optional
packs, so installs stay fast: set `ONBOARDING_PACKS` in `.env` to a comma list, or `all`.

| Pack | What it adds |
|---|---|
| `aws-data` | S3, Athena, Glue, Redshift, RDS, EMR, Kinesis and AppFlow operators (57 items) |
| `aws-ml` | SageMaker and Bedrock operators (26) |
| `aws-ops` | EC2, ECS, EKS, Lambda, CloudFormation, SSM, Step Functions, EventBridge, SNS, SQS and billing (38) |
| `sales-demo` | Postgres sales-reporting demo payloads (6) |
| `badge-demo` | dbt badge-attendance demo payloads (5) |

`blue-green-run.sh` asks which packs to load when `ONBOARDING_PACKS` is unset. A loaded pack stays
installed; to add one later, set it and re-run setup: `docker compose run --rm setup-helper`.

## Next
- [Production (Blue-Green)](/path?laui=getting-started-02-installation-03-production-blue-green&itemtype=doc.file&itemname=Production%20Blue%20Green) — zero-downtime deploys.
