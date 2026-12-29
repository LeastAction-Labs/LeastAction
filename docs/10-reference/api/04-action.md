# Action API

**Prefix**: `/api/v1/action`
**Authentication**: Required (Bearer token)

---

## POST `/api/v1/action`

Execute an action. Can either execute an existing action by LAUI or create and execute a new action.

### Access Control

**Router-Level Authorization**: This endpoint validates access permissions **before** reaching the service layer using FastAPI dependencies.

**Permission Checks**:
- If `item_laui` is provided (running existing action): User must have **view** permission on the action, and on `connection_laui` (if provided)
- If creating a new action:
  - User must have **edit** permission on `parent_laui`
  - User must have **view** permission on `connection_laui` (if provided)

**Why It Matters**: This is the **only** way to create action items. The generic `/api/v1/catalog/create` endpoint explicitly blocks `action` item types, ensuring all action creation flows through this controlled endpoint with proper permission validation and immediate execution.

### Request Body

`BaseCreateItemRequest` with `extra="allow"`:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `item_type` | string | Yes | Must be `"action"` |
| `item_laui` | ObjectId | Conditional | LAUI of existing action (if running existing) |
| `name` | string | Conditional | Required for new actions. Regex: `^[a-zA-Z0-9_\-]+\.action$` |
| `parent_laui` | ObjectId | Conditional | Required for new actions |
| `project_laui` | ObjectId | Conditional | Required for new actions |
| `account_laui` | ObjectId | Conditional | Required for new actions |
| `codeblock` | object | Conditional | Required for new actions. Python code to execute |
| `bashblock` | object | Conditional | Required for new actions. Bash setup code |
| `connection_laui` | ObjectId | No | Connection to use during execution |
| `action_variables` | object | No | Variables passed to the action |

### Variation 1: Execute Existing Action

```json
{
  "item_type": "action",
  "item_laui": "507f1f77bcf86cd799439011",
  "connection_laui": "60d5ecb54b24a67d8c8b4567",
  "action_variables": {
    "target_table": "users",
    "batch_size": 1000,
    "dry_run": false
  }
}
```

### Variation 2: Create and Execute New Action

```json
{
  "item_type": "action",
  "name": "cleanup-temp-files.action",
  "parent_laui": "60d5ecb54b24a67d8c8b1234",
  "project_laui": "60d5ecb54b24a67d8c8b5678",
  "account_laui": "60d5ecb54b24a67d8c8b9012",
  "codeblock": {
    "language": "python",
    "content": "import os\n\ndef run(context):\n    target_dir = context.get('action_variables', {}).get('target_dir', '/tmp')\n    count = 0\n    for f in os.listdir(target_dir):\n        if f.endswith('.tmp'):\n            os.remove(os.path.join(target_dir, f))\n            count += 1\n    return {'deleted_files': count}"
  },
  "bashblock": {
    "content": "pip install boto3"
  },
  "connection_laui": "60d5ecb54b24a67d8c8b4567",
  "action_variables": {
    "target_dir": "/tmp/staging"
  }
}
```

### Variation 3: Action Without Connection

```json
{
  "item_type": "action",
  "item_laui": "507f1f77bcf86cd799439011",
  "action_variables": {
    "message": "Hello from action"
  }
}
```

### Variation 4: Action With Empty Variables

```json
{
  "item_type": "action",
  "item_laui": "507f1f77bcf86cd799439011",
  "connection_laui": "60d5ecb54b24a67d8c8b4567"
}
```

### Success Response

**Status**: 200 OK

```json
{
  "result": {
    "deleted_files": 42,
    "status": "completed"
  }
}
```

The response shape depends on what the action's `run()` function returns.

### Error Responses

**422 Unprocessable Entity** — Wrong item type
```json
{"detail": "Only Action can be executed"}
```

**422 Unprocessable Entity** — item_type not action
```json
{"detail": "Request item_type must be 'action'"}
```

**422 Unprocessable Entity** — Schema validation failure
```json
{
  "detail": {
    "summary": "errors found in action.json",
    "validation_context": {
      "name": "regex pattern ^[a-zA-Z0-9_\\-]+\\.action$ not matched"
    }
  }
}
```

**404 Not Found** — Action not found
```json
{"detail": "Item not found"}
```

**500 Internal Server Error** — Execution failure
```json
{"detail": "Internal server error: Action execution timed out"}
```

---

## POST `/api/v1/action/sync`

Run an action in the API process and return its result. No task and no worker is involved. Pages use it to load data.

Only an action whose `sync` field is `true` can be run this way.

### Access Control

You need **view** permission on the action, and on `connection_laui` and `task_laui` if you send them. The action runs with your own access token, so it can only do what you may do.

### Request Body

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `item_laui` | ObjectId | Yes | The action |
| `connection_laui` | ObjectId | No | Connection to use |
| `task_laui` | ObjectId | No | Task to pass to the action |
| `action_variables` | object | No | Variables passed to the action |

```json
{
  "item_laui": "507f1f77bcf86cd799439011",
  "connection_laui": "60d5ecb54b24a67d8c8b4567",
  "action_variables": { "limit": 10 }
}
```

### Success Response

**Status**: 200 OK. `result` is what the action's `run()` returned.

```json
{ "result": { "runs": [], "schedule": null, "released_commit": null } }
```

If the action's `output_format` is set, the API checks the result against that format first. The formats are `run_status` and `run_details`; see [Project staging page](../../08-cicd/02-project-staging-page.md#connect-another-service).

### Jobs of a run

An action with the format `run_details` lists the jobs of one pipeline run, which can be thousands. The API reads all pages from the action once, keeps a copy, and answers from the copy. Send `view` to choose what you get:

| Field of `view` | Description |
|-------|-------------|
| `limit` | Jobs on one page, at most 100. `0` returns only the counts |
| `page_token` | `next_page_token` of the last answer |
| `states` | Only jobs in these states |
| `search` | Only jobs whose name contains this text |

```json
{
  "item_laui": "507f1f77bcf86cd799439011",
  "connection_laui": "60d5ecb54b24a67d8c8b4567",
  "action_variables": { "run_id": "1798465966" },
  "view": { "limit": 50, "states": ["failed"] }
}
```

### Error Responses

| Status | When |
|--------|------|
| 403 | You may not view the action, the connection or the task |
| 404 | An item does not exist |
| 422 | The action is not marked `sync`, it failed, or its result does not match its `output_format` |

If the action raises an exception, `message` is the text of that exception. `session_id` is the id under which the call was logged. To choose it yourself, send it in the header `X-Session-ID`.

```json
{
  "message": "No connection named 'dataform_betta' that you can view",
  "detail": "StartError in action 'LeastActionGitStagingStart'",
  "session_id": "4eab052c-2a54-4e80-96f9-5fb1a1747028"
}
```
| 504 | The action took longer than 20 seconds |

---

## Action Types in Task Context

Actions can also be attached to tasks and executed at different stages of the task lifecycle. See [Task API](/path?laui=getting-started-10-reference-api-03-task&itemtype=doc.file&itemname=03%20Task) for details.

| Action Type | When Executed | Blocking |
|-------------|--------------|----------|
| `create_actions` | During task creation, before the item is persisted | Yes — task is not created if action fails |
| `pre_actions` | After validation, before dispatch | Yes — task is not dispatched if action fails |
| `running_actions` | During execution, triggered by SLA | No — runs alongside the main task |
| `post_actions` | After task completes (success or failure) | No — runs asynchronously |

### Action Item Schema (in task context)

```json
{
  "laui": "507f1f77bcf86cd799439011",
  "name": "notify-slack.action",
  "session_id": "sess_abc123",
  "connection_laui": "60d5ecb54b24a67d8c8b4567",
  "connection": {},
  "action_variables": {"channel": "#alerts"},
  "user_laui": "60d5ecb54b24a67d8c8b9012",
  "sla": 5,
  "timeout": 300,
  "action_type": "pre_actions"
}
```

| Field | Type | Description |
|-------|------|-------------|
| `laui` | ObjectId | Action item LAUI |
| `name` | string | Action name |
| `session_id` | string | Session identifier |
| `connection_laui` | ObjectId | Connection to use |
| `connection` | object | Connection content (fetched at runtime) |
| `action_variables` | object | Variables passed to the action |
| `user_laui` | ObjectId | User who triggered the action |
| `sla` | int | SLA threshold in minutes (for running_actions) |
| `timeout` | int | Maximum execution time in seconds |
| `action_type` | string | One of: `create_actions`, `pre_actions`, `running_actions`, `post_actions` |
