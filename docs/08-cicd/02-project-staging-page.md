# **Project Staging Page**

## **Overview**

The **Git** tab of a project shows, for every commit, whether your pipeline ran it and whether your validations passed after that run, first in beta and then in prod.

It works with any service that runs your code from Git: Dataform, dbt, Airflow, a LeastAction workflow or your own. The page does not start those runs. Your pipeline keeps its own schedule, and the page reports on it.

You need:

- One Git repository with one branch for beta and one for prod.
- A Git connection with read access to it.
- Optional: a **run status action** for your service. [Two are included](#what-is-prebuilt), and you can [write your own](#connect-another-service).

To see it working first, open the **Git** tab of the project `sample_project_preview`: [dbt staging demo](03-dbt-staging-demo.md).

---

## **How It Works**

**When you open the Git tab.** The page makes two calls at the same time and shows each as soon as it answers.

```mermaid
flowchart LR
  page["Git tab"]
  page --> status["LeastActionGitStatus"]
  page --> results["LeastActionGitValidationStatus"]
  status --> git[("Git repository")]
  results --> la[("LeastAction catalog<br/>and task history")]
  results --> run["Run status action<br/>named in the stage's settings,<br/>such as GCPDataformRunStatus"]
  results --> jobs["Run details action<br/>such as GCPDataformRunDetails"]
  run --> service[("Your service:<br/>Dataform, dbt, Airflow, ...")]
  jobs --> service
```

**When you open a view.** Lists are loaded one page at a time.

```mermaid
flowchart LR
  jobsview["Jobs view"] --> jobs["Run details action"]
  jobs --> copy[("Kept copy of<br/>the run's jobs")]
  copy -->|only if new or changed| service[("Your service")]
  valview["Validations view"] --> val["LeastActionGitValidationDetails"]
  val --> la[("LeastAction catalog<br/>and task history")]
```

**In the background.** This keeps running while nobody looks at the page.

```mermaid
flowchart TB
  start["Start button"] --> starter["LeastActionGitStagingStart"]
  starter -->|creates| monitor["Task beta_git_monitor<br/>operator LeastActionGitMonitor<br/>every 5 minutes"]
  monitor -->|reads files from| repo[("Git repository")]
  monitor -->|creates and updates| task["Validation tasks"]
  task -->|before each run| check["LeastActionCheckRunStep"]
  check -->|asks if the step is done| runs["Run status and run details<br/>actions of the stage"]
  task -->|when the step is done| operator["The validation's operator,<br/>such as PostgresqlValidatorSQL"]
```

### **What calls what**

| When | Called | What it does | Where its name is set |
|---|---|---|---|
| The page opens, or you select **Refresh** | `LeastActionGitStatus` | Reads commits, and which of them are on prod | Fixed |
| The same | `LeastActionGitValidationStatus` | Decides the status of each commit and counts its jobs and validations. It calls the two actions below | Fixed |
| During that call, and before a validation runs | The run status action | Reads the latest runs of your pipeline from the service | `run_status.action` in the stage settings |
| The same, and when you open **Jobs** | The run details action | Lists the jobs of one run | Found by name, or `run_status.details_action` |
| You open **Validations** | `LeastActionGitValidationDetails` | Lists the validations of one commit and their results | Fixed |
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
| `LeastActionGitStatus`, `LeastActionGitValidationStatus`, `LeastActionGitValidationDetails`, `LeastActionGitStagingStart` | Actions | Every service |
| `LeastActionCheckRunStep` | Action | Every service |
| `LeastActionGitMonitor` | Operator | Every service |
| `GithubToken` | Connection | Git repositories |
| `LeastActionWorkflowRunStatus`, `LeastActionWorkflowRunDetails` | Run status and run details actions | [A pipeline that is a LeastAction workflow](#use-a-leastaction-workflow), with dbt or any other operator |
| `GCPDataformRunStatus`, `GCPDataformRunDetails` | Run status and run details actions | [Dataform](../02-installation/06-dataform-integration.md) |
| `Dataform` | Connection | Dataform |
| `DBTRunModel` | Operator for jobs | dbt, through the dbt server |
| `GCPBigQueryValidatorSQL` | Operator for validations | BigQuery |
| `PostgresqlValidatorSQL` | Operator for validations | PostgreSQL |

There is no prebuilt run status action for dbt Cloud, Airflow or other services yet. [Write one](#connect-another-service) and name it in the stage settings.

You provide the repository, the connections with your logins, and the validation files.

---

## **Start a Stage**

Open the project, select the **Git** tab and select **Start** in the Beta or Prod box. You need edit access to the project.

| Field | What to enter |
|---|---|
| Repository, branch, folder | Where the stage's validation files are |
| Git connection | Has read access to the repository |
| Run status action | Reports the runs of your pipeline. Leave it empty if there is none for your service. If it needs variables, add them to the stage settings after Start |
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
- `run_status` names the action that reports runs, its connection and its variables. The same connection and variables are passed to the action that lists the jobs. Add `details_action` if that one does not follow the [naming rule](#the-two-actions).
- `parameters` can be used in validation payloads, for example `{{ gcp_project }}`. LeastAction adds `{{ staging }}` (`beta` or `prod`) and `{{ report_folder }}`.

---

## **Add a Validation**

Add a file to the validations folder on the branch. The format is the one of [Git to task](01-git-to-task.md), and any operator can be used. The monitor creates or updates the task within 5 minutes. A large first import takes longer: 2,000 validations took about three minutes on a laptop.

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

`LeastActionCheckRunStep` makes the validation wait until the pipeline's scheduled run has completed that step, so it never checks old data. A step is the name of a job in the run: a table, a dbt model or an Airflow task. The **Jobs** view shows the names. If the step fails, the validation waits for the next scheduled run that completes it. Runs that a person started do not count.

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

The tab has three views. A number in one view opens the matching list in the next.

| View | Shows |
|---|---|
| **Commits** | One row for each commit on beta, newest first: its status, and for beta and prod the run, the number of jobs and the number of validations |
| **Jobs** | The jobs of one run, such as tables or dbt models, with their state, duration, error and the validations that wait for them |
| **Validations** | The validations of one commit in one stage, with their checks and report |

Lists show problems first. You can filter them by state and search by name, and they load page by page, so runs with thousands of jobs work the same way.

| Status of a commit | Meaning |
|---|---|
| Not picked up by beta yet | The service has not compiled or released the commit yet |
| Waiting for a run in beta | No run has used this commit yet |
| Running in beta | The run is going on |
| Counting… | The jobs of the run are being read for the first time. The page updates by itself |
| Validating in beta | The run succeeded, and validations are still to come |
| Failed in beta | The run or a validation failed, or a validation is blocked by a failed job |
| Validated in beta | A full run succeeded and all validations passed after it |
| Done in beta, no validations | The run succeeded, but the stage has no validations |

The status names prod once prod has run the commit.

A run covers its own commit and every earlier commit that it contains. If the service does not report commits, a run is matched to the commit that was synced last when the run started.

A validation result counts only if it started after its job was done in that run, and before the next run. A result from another time is never shown as passed for the commit.

**Rerun** repeats one validation, or all failed ones after you confirm. **Sync now** checks the branch without waiting for the monitor.

### **Full screen and saved links**

**Full screen** hides the rest of LeastAction. The address of the page always holds the view, the stage, the run or commit, the filters and the search text. Bookmark it or send it to a colleague to open the same view again. They need access to the project, and must be signed in before they open the link: signing in leads to the home page.

You can also write the address yourself, starting from the address of the Git tab:

```
/path?itemtype=folder.project&itemname=<name>&laui=<id>&tab=git&view=validations&stage=prod&state=failed&full=true
```

| Value | Meaning |
|---|---|
| `view` | `commits`, `jobs` or `validations` |
| `stage` | `beta` or `prod` |
| `run` | Id of a run, for `jobs`. Leave it out for the latest run |
| `commit` | Full commit id, for `validations`. Leave it out for the latest commit that ran |
| `state` | One or more states separated by commas, such as `failed,blocked` |
| `q` | Search text |
| `full` | `true` for full screen |

If a saved run or commit is no longer in the list, the page says so and shows the latest one.

### **How current the page is**

The page asks your service as little as possible. **Refresh** skips the first two rows and reads again.

| Data | Read again after |
|---|---|
| Commits | 20 seconds |
| Runs | 10 seconds |
| Jobs of a run that is going on | 1 minute, or as soon as the run has ended |
| Jobs of a finished run | Never. The copy is kept for 30 days |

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

## **Use a LeastAction Workflow**

If LeastAction itself runs your pipeline, you need no extra service. Put the tasks of one stage in one workflow, with the same schedule, and name the workflow in the stage settings:

```json
"run_status": {
  "action": "LeastActionWorkflowRunStatus",
  "variables": { "workflow_laui": "<id of the workflow>" }
}
```

- The workflow is the pipeline, and its tasks are the jobs.
- All tasks with the same logical date are one run.
- A task tells which commit it ran by returning `commit` in its result. `DBTRunModel` does this when the dbt server builds from a Git branch.

The [dbt staging demo](03-dbt-staging-demo.md) is set up this way.

---

## **Connect Another Service**

Write two actions: one that reads the latest runs of your service, and one that lists the jobs of a run. Nothing else in LeastAction needs to know about the service.

### **The two actions**

| | Run status | Run details |
|---|---|---|
| Name | `<Service>RunStatus` | `<Service>RunDetails` |
| `sync` | `true` | `true` |
| `output_format` | `run_status` | `run_details` |
| Gets | The stage's connection and variables | The same, and `run_id`, `limit` and `page_token` |

LeastAction finds the second action by the first one's name: `AirflowRunStatus` belongs to `AirflowRunDetails`. For other names, set `run_status.details_action` in the stage settings.

The API checks every result, and refuses one that does not match with a message that names the wrong field. Unknown fields are refused too, so a typing error does not go unnoticed. See [Write an action](../05-building-pipelines/02-write-an-action.md#sync-actions).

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
      "url": "https://example.com/runs/1"
    }
  ],
  "schedule": { "cron": "0 6 * * *", "time_zone": "Europe/Berlin" },
  "released_commit": "9f2c1e7ab0d34c5f8e6a7b1c2d3e4f5a6b7c8d9e"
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
| `schedule` | No | Cron and time zone. Without it, set `schedule` in the stage settings |
| `released_commit` | No | The commit that the next run will use |

### **The run_details format**

One page of the jobs of one run. LeastAction asks for page after page, keeps a copy, and serves filters, search and counts from the copy.

```json
{
  "state": "succeeded",
  "items": [
    {
      "name": "analytics.orders",
      "state": "succeeded",
      "start": "2026-05-02T04:01:00Z",
      "end": "2026-05-02T04:05:00Z",
      "error": null,
      "url": null
    }
  ],
  "next_page_token": null
}
```

| Field | Required | Meaning |
|---|---|---|
| `state` | Yes | The state of the run, not of this page |
| `final` | No | `false` if a finished run can still change, for example because a job can be repeated. By default a finished run is read only once |
| `items[].name` | Yes | The name that validations use as `step` |
| `items[].state` | Yes | The same states as a run |
| `items[].start`, `end`, `error`, `url` | No | Times, the reason of a failure, and a link to the job |
| `next_page_token` | No | Passed back as `page_token` to get the next page. Leave it out on the last page |

### **Example: Airflow**

Airflow does not report which commit it ran, so this example leaves `commit` out. It is for the Airflow 2 REST API with basic authentication. It has not been tested against a server; adapt it to your version.

`AirflowRunStatus`, with `output_format` set to `run_status`:

```python
import requests

STATES = {"success": "succeeded", "failed": "failed", "running": "running"}


def run(least_action_action_object, dag_id, cron, limit=10, **kwargs):
    connection = least_action_action_object["connection"]
    response = requests.get(
        f"{connection['base_url']}/api/v1/dags/{dag_id}/dagRuns",
        params={"limit": limit, "order_by": "-execution_date"},
        auth=(connection["username"], connection["password"]),
        timeout=10,
    )
    response.raise_for_status()
    runs = [
        {
            "id": item["dag_run_id"],
            "state": STATES.get(item["state"], "pending"),
            "scheduled": item["run_type"] == "scheduled",
            "start": item["start_date"],
            "end": item["end_date"],
        }
        for item in response.json()["dag_runs"]
    ]
    return {"runs": runs, "schedule": {"cron": cron}}
```

`AirflowRunDetails`, with `output_format` set to `run_details`:

```python
import requests

STATES = {
    "success": "succeeded", "failed": "failed", "upstream_failed": "failed",
    "running": "running", "skipped": "skipped", "removed": "skipped",
}


def run(least_action_action_object, dag_id, run_id, limit=100, page_token=None, **kwargs):
    connection = least_action_action_object["connection"]
    offset = int(page_token or 0)
    size = min(int(limit), 100)

    def get(path, **params):
        response = requests.get(
            f"{connection['base_url']}/api/v1/dags/{dag_id}/dagRuns/{run_id}{path}",
            params=params,
            auth=(connection["username"], connection["password"]),
            timeout=10,
        )
        response.raise_for_status()
        return response.json()

    page = get("/taskInstances", limit=size, offset=offset)
    items = [
        {
            "name": task["task_id"],
            "state": STATES.get(task["state"], "pending"),
            "start": task["start_date"],
            "end": task["end_date"],
        }
        for task in page["task_instances"]
    ]
    more = offset + size < page["total_entries"]
    return {
        "state": STATES.get(get("")["state"], "pending"),
        # A task can be cleared and run again after the run has finished.
        "final": False,
        "items": items,
        "next_page_token": str(offset + size) if more else None,
    }
```

The page waits at most 20 seconds for an action, so read only the latest runs.

---

## **Ask an Agent**

An agent that is connected through [MCP](../06-ai/05-mcp.md) can read the same information: "Why did the newest commit fail in beta?" or "Is beta ready for prod?". It uses `get_git_staging_status`, `get_git_staging_validations` and `get_git_staging_jobs`, which run the same actions as the page and only read. The skill `git_staging.md` explains the page to it.

---

## **Permissions**

- The page shows only tasks that you may view.
- Start needs edit access to the project.
- To see runs and jobs, you need view access to the run status action, the run details action and their connection. Without it, the page shows the reason in the stage's header and still shows Git and validations.

---

## **Troubleshooting**

| Problem | What to do |
|---|---|
| The scheduler is not running | Start the project's scheduler on the **Scheduler** tab. The monitor and the validations need it |
| "Runs: …" in the stage's header | The run status action failed. The text gives the reason |
| "did not return the run_status format" or "run_details format" | Correct the field that the message names in your action |
| A file shows an error | Correct the header. The monitor tries again on its next check |
| A validation "is not in the run" or keeps waiting | Compare its `step` with the names in the **Jobs** view. They must be the same |
| A task "is in the trash" | Restore it or delete it permanently |
