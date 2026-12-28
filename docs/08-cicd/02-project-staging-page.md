# **Project Staging Page**

## **Overview**

The **Git** tab of a project shows, for every commit, whether your pipeline ran it and whether your validations passed after that run, first for beta and then for prod.

It works with any service that runs your code from Git: Dataform, dbt, Airflow or your own. LeastAction does not start those runs. Your service keeps its own schedule, and the page reports on it.

You need:

- One Git repository with one branch for beta and one for prod.
- A Git connection with read access to it.
- Optional: a **run status action** for your service. `GCPDataformRunStatus` is included; see [Dataform integration](../02-installation/06-dataform-integration.md). For another service, see [Connect another service](#connect-another-service).

To try the page with sample data, without a pipeline, see [Test it with sample data](../../backend/src/core/staging/README.md#test-it-with-sample-data).

---

## **How It Works**

**When you open the Git tab.** The two calls marked 1 run together. The run status action needs the stage settings that `LeastActionGitRunDetails` returns, so it comes after.

```mermaid
flowchart LR
  page["Git tab"]
  page -->|1| status["LeastActionGitStatus"]
  page -->|1| details["LeastActionGitRunDetails"]
  page -->|2| run["Run status action<br/>named in the stage's settings,<br/>such as GCPDataformRunStatus"]
  status --> git[("Git repository")]
  details --> la[("LeastAction catalog<br/>and task history")]
  run --> service[("Your service:<br/>Dataform, dbt, Airflow, ...")]
```

**In the background.** This keeps running while nobody looks at the page.

```mermaid
flowchart TB
  start["Start button"] --> starter["LeastActionGitStagingStart"]
  starter -->|creates| monitor["Task beta_git_monitor<br/>operator LeastActionGitMonitor<br/>every 5 minutes"]
  monitor -->|reads files from| repo[("Git repository")]
  monitor -->|creates and updates| task["Validation tasks"]
  task -->|before each run| check["LeastActionCheckRunStep"]
  check -->|asks if the step is done| runs["Run status action<br/>of the stage"]
  task -->|when the step is done| operator["The validation's operator,<br/>such as GCPBigQueryValidatorSQL"]
```

### **What calls what**

| When | Called | What it does | Where its name is set |
|---|---|---|---|
| The page opens, or you select **Refresh** | `LeastActionGitStatus` | Reads commits, and which of them are on prod | Fixed |
| The same | `LeastActionGitRunDetails` | Reads the stage settings, the validations and their results | Fixed |
| After that, once for each stage | The run status action | Reads the latest runs of your pipeline from the service | `run_status.action` in the stage settings |
| You select **Start** | `LeastActionGitStagingStart` | Creates the stage's folders, settings and monitor task | Fixed |
| Every 5 minutes, or you select **Sync now** | `LeastActionGitMonitor` | Creates and updates validation tasks from the files in Git | Fixed |
| Before a validation runs | `LeastActionCheckRunStep` | Waits until the pipeline has completed the step | `pre_actions` in the validation file |
| A validation runs, or you select **Rerun** | The validation's operator | Checks the data | `operator_name` in the validation file |

The fixed ones only work with Git and LeastAction itself, so they are the same for every service. The service is chosen for each stage of each project: one project can show Dataform and another dbt.

Opening the page only reads. It never starts a pipeline run or a validation.

### **What is prebuilt**

Setup adds these to the catalog. Every project can use them.

| Item | Type | Works with |
|---|---|---|
| `LeastActionGitStatus`, `LeastActionGitRunDetails`, `LeastActionGitStagingStart` | Actions | Every service |
| `LeastActionCheckRunStep` | Action | Every service |
| `LeastActionGitMonitor` | Operator | Every service |
| `GithubToken` | Connection | Git repositories |
| `GCPDataformRunStatus` | Run status action | Dataform |
| `Dataform` | Connection | Dataform |
| `GCPBigQueryValidatorSQL` | Operator for validations | BigQuery |
| `PostgresqlValidatorSQL` | Operator for validations | PostgreSQL |

There is no prebuilt run status action for dbt, Airflow or other services yet. [Write one](#connect-another-service) and name it in the stage settings.

You provide the repository, the connections with your logins, and the validation files.

---

## **Start a Stage**

Open the project, select the **Git** tab and select **Start** in the Beta or Prod box. You need edit access to the project.

| Field | What to enter |
|---|---|
| Repository, branch, folder | Where the stage's validation files are |
| Git connection | Has read access to the repository |
| Run status action | Reports the runs of your pipeline. Leave it empty if there is none for your service |
| Run status connection | Used by that action for this stage |
| Warehouse connection | Validation files refer to it as `warehouse`, so the same file works for beta and prod |

Start creates these items and runs the monitor once. It is safe to repeat: existing items are kept.

| Item | Purpose |
|---|---|
| Workflow `beta_validations` | Holds the validation tasks |
| Config `beta_stage` in that workflow | The stage's settings |
| Workflow `beta_monitor` with the task `beta_git_monitor` | Checks the branch every 5 minutes |
| Asset folder `beta_reports` | For validation reports |

The prod stage has the same items, named `prod_…`.

### **Stage settings**

To change them later, for example to use another run status action, select **Settings** in the stage's box on the Git tab, then **Edit**. This opens the `beta_stage` config:

```json
{
  "schedule": "0 4 * * *",
  "git": {
    "repo_url": "https://github.com/org/repo.git",
    "branch": "beta",
    "folder_path": "validations",
    "connection": "GithubToken",
    "connections": { "warehouse": "bigquery_beta" }
  },
  "run_status": {
    "action": "GCPDataformRunStatus",
    "connection": "dataform_beta",
    "variables": { "workflow_config": "daily" }
  },
  "parameters": { "gcp_project": "shop-beta" }
}
```

- `schedule` is the UTC cron of validations that name no `frequency`. Start reads it from the run status action. With daylight saving it uses the earlier of the two UTC times, so a validation waits for the run instead of missing it.
- `git.connections` gives connections a name that is the same in both stages.
- `run_status` names the action that reports runs, its connection and its variables.
- `parameters` can be used in validation payloads, for example `{{ gcp_project }}`. LeastAction adds `{{ staging }}` (`beta` or `prod`) and `{{ report_folder }}`.

---

## **Add a Validation**

Add a file to the validations folder on the branch. The format is the one of [Git to task](01-git-to-task.md), and any operator can be used. The monitor creates or updates the task within 5 minutes.

```sql
/*
{
  "name": "orders_check",
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "actions": {
    "pre_actions": [
      {
        "action_name": "LeastActionCheckRunStep",
        "action_variables": { "step": "analytics.orders" }
      }
    ]
  }
}
*/
<the operator's payload>
```

`LeastActionCheckRunStep` makes the validation wait until the pipeline's scheduled run has completed that step, so it never checks old data. A step is whatever your service calls it: a table, a dbt model or an Airflow task. If the step fails, the validation waits for the next scheduled run that completes it. Runs that a person started do not count.

Extra header fields on this page:

| Field | Meaning |
|---|---|
| `stages` | `["beta"]` or `["prod"]` for a validation of one stage. Default: both |
| `frequency` | Default: the stage's `schedule` |

Notes:

- The monitor, not the header, sets the partition: `beta` or `prod`.
- A task that is running is updated on the next check.
- When a file is deleted, its task is kept and shown as removed, so its history is not lost. Delete the task yourself if you do not need it.

---

## **Read the Page**

Each row is a commit on the beta branch, newest first, with its state in beta and in prod.

| Status | Meaning |
|---|---|
| Not compiled yet | The service has not picked up the commit yet |
| Waiting for run | No run has used this commit yet |
| In progress | The run is going on, or validations are still to come |
| Failed | The run or a validation failed |
| Validated | A full run succeeded and all validations passed after it |
| No validations | The run succeeded, but the stage has no validations |

A run covers its own commit and every earlier commit that it contains. If the service does not report commits, a run is matched to the commit that was synced last when the run started.

A validation result counts only if it started after its step was done in that run, and before the next scheduled run. A result from another time is never shown as passed for the commit.

Select a commit to see its runs, steps and validations with their checks and report. **Rerun** repeats one validation. **Sync now** checks the branch without waiting for the monitor. **All runs** lists every run and validation, including older ones.

### **Merging to prod**

Use a normal merge from beta to prod. The commits stay the same, so each row can show both stages.

A squash merge or a hotfix creates a commit that beta does not have. The page lists it under **No matching beta commit: ordered by run time**, and cannot show which beta commits it contains.

---

## **Validation Output**

The page shows the output of any operator. To show checks and a report, return this from `run`:

```json
{
  "execution_type": "sync",
  "status": "failed",
  "error": "1 of 2 checks failed: Orders are loaded",
  "result": {
    "message": "1 of 2 checks passed",
    "checks": [
      { "name": "Orders are loaded", "status": "failed", "value": "0", "expected": "> 0" }
    ],
    "report_laui": "66f0c0a1b2c3d4e5f6a7b8c9",
    "links": [{ "label": "Query", "url": "https://example.com/query/1" }]
  }
}
```

- Every field of `result` is optional.
- A check's `status` is `passed`, `warning`, `failed` or `skipped`.
- `report_laui` is the id of a catalog item, such as an HTML report. Links must start with `https://`.
- `status` decides whether the validation passed. The checks only explain it.

`PostgresqlValidatorSQL` and `GCPBigQueryValidatorSQL` return this format.

---

## **Connect Another Service**

Write one action that reads the latest runs of your service and returns them in the `run_status` format. Nothing else in LeastAction needs to know about the service.

Set `sync` to `true` and `output_format` to `run_status` on the action. The API then checks every result, and refuses one that does not match with a message that names the wrong field. See [Write an action](../05-building-pipelines/02-write-an-action.md#sync-actions).

### **The run_status format**

```json
{
  "runs": [
    {
      "id": "scheduled__2026-05-02",
      "commit": "9f2c1e7ab0d34c5f8e6a7b1c2d3e4f5a6b7c8d9e",
      "state": "succeeded",
      "scheduled": true,
      "start": "2026-05-02T04:00:00Z",
      "end": "2026-05-02T04:20:00Z",
      "url": "https://example.com/runs/1",
      "steps": [
        {
          "name": "analytics.orders",
          "state": "succeeded",
          "start": "2026-05-02T04:01:00Z",
          "end": "2026-05-02T04:05:00Z",
          "error": null
        }
      ]
    }
  ],
  "schedule": { "cron": "0 6 * * *", "time_zone": "Europe/Berlin" },
  "released_commit": "9f2c1e7ab0d34c5f8e6a7b1c2d3e4f5a6b7c8d9e",
  "step_label": "tables"
}
```

| Field | Required | Meaning |
|---|---|---|
| `runs` | Yes | The latest runs, in any order. It may be empty |
| `runs[].id` | Yes | The service's id of the run |
| `runs[].state` | Yes | `pending`, `running`, `succeeded`, `failed`, `skipped` or `cancelled` |
| `runs[].commit` | No | The full 40-character commit id. Leave it out if the service does not know it |
| `runs[].scheduled` | No | `false` for a run that a person started. Default: `true` |
| `runs[].start`, `end` | No | Times with a time zone |
| `runs[].url` | No | Link to the run in the service |
| `runs[].steps` | No | Each has `name` and `state`, and optionally `start`, `end` and `error` |
| `schedule` | No | Cron and time zone. Without it, set `schedule` in the stage settings |
| `released_commit` | No | The commit that the next run will use |
| `step_label` | No | What the service calls its steps. Default: `steps` |

Unknown fields are refused, so a typing error does not go unnoticed.

### **Example: Airflow**

Airflow does not report which commit it ran, so this example leaves `commit` out.

```python
import requests

STATES = {
    "success": "succeeded", "failed": "failed", "upstream_failed": "failed",
    "running": "running", "skipped": "skipped", "removed": "skipped",
}


def run(least_action_action_object, dag_id, cron, limit=10, **kwargs):
    connection = least_action_action_object["connection"]
    session = requests.Session()
    session.auth = (connection["username"], connection["password"])
    base = connection["base_url"] + "/api/v1/dags/" + dag_id + "/dagRuns"

    def get(url, **params):
        response = session.get(url, params=params, timeout=10)
        response.raise_for_status()
        return response.json()

    runs = []
    for item in get(base, limit=limit, order_by="-execution_date")["dag_runs"]:
        tasks = get(base + "/" + item["dag_run_id"] + "/taskInstances")["task_instances"]
        runs.append({
            "id": item["dag_run_id"],
            "state": STATES.get(item["state"], "pending"),
            "scheduled": item["run_type"] == "scheduled",
            "start": item["start_date"],
            "end": item["end_date"],
            "steps": [
                {
                    "name": task["task_id"],
                    "state": STATES.get(task["state"], "pending"),
                    "start": task["start_date"],
                    "end": task["end_date"],
                }
                for task in tasks
            ],
        })
    return {"runs": runs, "schedule": {"cron": cron}, "step_label": "tasks"}
```

This example is for the Airflow 2 REST API with basic authentication. It has not been tested against a server; adapt it to your version.

The page waits at most 20 seconds for an action, so read only the latest runs.

---

## **Permissions**

- The page shows only tasks that you may view.
- Start needs edit access to the project.
- To see runs, you need view access to the run status action and to its connection. Without it, the page shows the reason in the stage's header and still shows Git and validations.

---

## **Troubleshooting**

| Problem | What to do |
|---|---|
| The scheduler is not running | Start the project's scheduler on the **Scheduler** tab. The monitor and the validations need it |
| "Runs: …" in the stage's header | The run status action failed. The text gives the reason |
| "did not return the run_status format" | Correct the field that the message names in your action |
| A file shows an error | Correct the header. The monitor tries again on its next check |
| A validation stays on Waiting for step | Compare `step` with the step names in the commit's details. They must be the same |
| A task "is in the trash" | Restore it or delete it permanently |
