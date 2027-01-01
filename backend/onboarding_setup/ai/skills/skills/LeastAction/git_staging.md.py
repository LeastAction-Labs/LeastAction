# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
skill = {
    "description": "Git staging: read which commits ran and were validated in beta and prod, explain failures, add validations, start a stage and connect a pipeline service. Works with any service: dbt, Dataform, Airflow or a LeastAction workflow.",
    "content": """\
# Git staging - beta and prod of a project

## What it is

The Git tab of a project follows each commit through beta and then prod:

    commit -> the pipeline runs it -> validations check the data after that run -> status

The page does not start the pipeline. The pipeline keeps its own schedule and LeastAction reports on it.
Each stage (beta, prod) follows one branch.

- **Monitor**: the task `beta_git_monitor` or `prod_git_monitor`. Every 5 minutes it creates and updates
  validation tasks from the files on the branch. The project's scheduler must be running.
- **Validations**: tasks in the workflow `beta_validations` or `prod_validations`. Git is the source: the
  monitor overwrites changes made to these tasks. Change the file in Git instead.
- **Settings**: the config `beta_stage` or `prod_stage`. It names the run status action of the service.

## Which tool

| To | Use |
|---|---|
| See commits and their status, the runs, the schedule | `get_git_staging_status(project_laui)` |
| See why a commit failed or still waits | `get_git_staging_validations(project_laui, stage, commit)` |
| See one validation's checks with value and expected | `get_git_staging_validations(project_laui, task_laui=...)` |
| See the jobs of a run and their errors | `get_git_staging_jobs(project_laui, stage, run_id)` |
| Read the logs of a validation | `get_task_logs(task_laui, session_id)` with the `session_id` of its run |
| Look at the data itself | `inspect_data(connection_laui, sql)` with the validation's connection |
| Read a new commit without waiting 5 minutes | `run_task(stages.<stage>.monitor.task_laui)` |
| Repeat a validation | `run_task(task_laui)`. See "Repeat a validation" |
| Start a stage | `run_action` on `LeastActionGitStagingStart`. See "Start a stage" |

Find the project first: `search_catalog(item_type="folder.project", name=...)`.

Do not use `run_action` to read staging data. It only returns true or false.

## Status of a commit in a stage

| status | Meaning |
|---|---|
| not_compiled | The service has not picked up the commit yet |
| waiting | No run has used the commit yet. `stages.<stage>.schedule.next_run` says when the next one is |
| running | The run is going on |
| counting | Jobs are being counted. Ask again in a few seconds |
| in_progress | The run succeeded, validations are still to come |
| failed | The run or a validation failed, or a validation is blocked by a failed job |
| validated | A full run succeeded and every validation passed after it |
| no_validations | The run succeeded and the stage has no validations |
| null | The commit is not on that branch |

- A run covers its commit and all earlier ones. `included_in` names the commit that ran. One failure
  therefore marks several commits as failed: the cause is usually in one of them, not in each.
- Only results from after the run count. Never call a commit validated because an older result passed.
- `waiting` is not a failure. Do not report it as one.

## Explain a failure

1. `get_git_staging_status`: check `scheduler_running`, `run_error` and `monitor.last_error` first. If one of
   these is wrong, that is the answer.
2. `get_git_staging_validations(states=["failed", "blocked"])` for the failed commit.
3. Blocked: `reason` names the job. Read it with `get_git_staging_jobs(states=["failed"])`. Fix the job.
4. Failed: read the checks with `task_laui`, then prove the cause with `inspect_data`.
5. Compare the commits between the last validated one and the failed one to find the change.
6. Report: the commit, the check with its value and expected value, the cause, and the change to make.

The fix is a commit on the beta branch. These tools do not commit: give the user the change to make, unless
you were given access to the repository in another way. Never weaken or delete a validation to make it pass,
unless the user says that the check itself is wrong.

## Is beta ready for prod?

Yes only if the newest beta commit is `validated` in beta. Then the user merges beta into prod with a normal
merge, not a squash: a squash creates a commit that beta does not have, so the stages can no longer be
compared. After the merge, prod has to run and validate the commits itself.

## Add a validation

Give the user a file for the validations folder of the branch (`settings.folder_path`):

    /*
    {
      "name": "orders_check",
      "operator_name": "PostgresqlValidatorSQL",
      "connection_name": "warehouse",
      "actions": {"pre_actions": [
        {"action_name": "LeastActionCheckRunStep", "action_variables": {"step": "orders"}}
      ]}
    }
    */
    <the operator's payload>

- `step` is a job name exactly as `get_git_staging_jobs` shows it. The validation waits for that job.
- `warehouse` is mapped to a real connection for each stage in the settings, so one file works for both.
- `"stages": ["beta"]` limits it to one stage. `frequency` defaults to the schedule of the stage.
- Read the payload format in the guide of the operator, and copy the style of a file that exists.
- Do not create the task yourself. The monitor creates it after the file is committed.

## Repeat a validation

- `run_task(task_laui)` works when `rerun_date` of the item is null, as it is for a failed one.
- If `rerun_date` is set, the task already points at its next date and `run_task` would run that one. Ask the
  user to select **Rerun** on the Git tab.
- A repeat checks the same data. It helps after an outage, not after a real data problem.

## Start a stage

1. Ask for the repository, branch, folder, Git connection, warehouse connection, and the service that runs
   the pipeline. Get the names of connections with `search_catalog`. Never ask for a password or token:
   they belong in a connection.
2. Choose the run status action: `search_catalog(item_type="action", extra_filters={"output_format":
   "run_status"})`. `LeastActionWorkflowRunStatus` is for pipelines that LeastAction runs itself, including
   dbt, and needs the variable `workflow_laui`. `GCPDataformRunStatus` is for Dataform. If none fits, leave it
   out: validations then run after each synced commit.
3. Show the settings and wait for a yes. Then run `LeastActionGitStagingStart` with `run_action`:

       {"project_laui": "...", "stage": "beta", "settings": {
         "git": {"repo_url": "...", "branch": "beta", "folder_path": "validations",
                 "connection": "GithubToken", "connections": {"warehouse": "<connection name>"}},
         "run_status": {"action": "...", "connection": "<connection name>", "variables": {}}}}

4. If `result` is false, it did not start. The reason is in the action's log: find
   `LeastActionGitStagingStart.log` with `list_session_log_files(session_id=<session_id>)` and read its `path`
   with `read_log_file`. If `result` is true, check with `get_git_staging_status` that `started` is true, and
   that `run_error` and `monitor.last_error` are empty.

It is safe to repeat: existing items are kept, so it does not change settings. To change them, edit the config
`<stage>_stage` (`settings.config_laui`).

## Connect another service

Write two sync actions, `<Service>RunStatus` and `<Service>RunDetails`. Nothing else has to know the service.
Read the formats first: `get_doc("08-cicd/02-project-staging-page.md")`, "Connect Another Service".

## The demo

A new installation has a working example in the project `sample_project_preview`. One validation,
`revenue_check`, fails in beta on purpose. To fix it, the user runs `docker compose exec git-demo demo fix`,
and `docker compose exec git-demo demo release` to release. Guide:
`get_doc("08-cicd/03-dbt-staging-demo.md")`.
""",
}

prompt = (
    "Read and explain a project's Git staging: which commits ran and were validated in beta and prod, "
    "why a validation failed, whether beta is ready for prod, and how to add validations or start a stage."
)

publisher = "LeastAction"

metadata = {
    "service": "Git",
    "category": "Staging",
    "tags": ["staging", "git", "validation", "beta", "prod", "release", "skill"],
}

version_details = {
    "version": "0.0.0",
    "core": ["0.*"],
}
