# Project staging (the Git tab)

What this module does, why it is built this way, and how to test it.
For how to use the page, see [Project staging page](../../../../docs/08-cicd/02-project-staging-page.md).

## What it is for

A pipeline (Dataform, dbt, Airflow, a LeastAction workflow) runs on its own schedule, from one Git
repository with a beta and a prod branch. Before, nothing showed whether a given commit had run, and whether the
data was checked after that run. The Git tab, the first tab of a project, shows both per commit:

    commit -> beta run -> validations -> merged to prod -> prod run -> validations

## Decisions, and why

| Decision | Why |
|---|---|
| LeastAction does not start pipeline runs | The service's own schedule stays in charge |
| Core knows no service. Each service is two actions: `run_status` lists its runs, `run_details` the jobs of one run | The page also has to work for dbt, Airflow and others. No service may be hardcoded here |
| The API checks the formats | The page can rely on the data whoever wrote the action |
| The server decides each commit's status, the page only shows it | With thousands of validations the browser would have to load them all |
| Runs and jobs are separate actions | The first page only needs counts. A run can have thousands of jobs |
| The jobs of a run are copied to Mongo (`run_job_copies`) and pages, filters and counts come from the copy | A finished run is read from the service once, whoever looks. Many services cannot filter or search |
| `LeastActionCheckRunStep` gives up after 8 seconds and asks again after a minute | The API blocks a process while it waits for a pre-action, and this check calls the API. When every process waits, none can answer, and LeastAction stands still until the check gives up |
| The page waits at most 8 seconds for a service | A service that does not answer costs its runs, not the whole page |
| `final: false` for workflow runs | A task can be repeated after its run has finished |
| The monitor saves two configs, `…_monitor_state` and `…_monitor_files` | Config content is versioned. The large one is only saved when a file changed, not every 5 minutes |
| The monitor works in batches of 100 and saves after each | A check that is cut off continues where it was |
| Sync actions (`POST /api/v1/action/sync`) | The page needs an answer at once, without a task or a worker |
| Validations are normal tasks, made from files in Git | Any operator works, and history, retries and alerts already exist |
| A validation waits for its step with `LeastActionCheckRunStep` | It must not check data from before the run |
| A result counts only if it ran after its step finished and before the next scheduled run | Otherwise an old result would show a new commit as passed |
| A normal merge to prod is recommended | A squash merge creates a commit that beta does not have, so it can only be ordered by time |

## How the page gets its data

| Data | Action | Source |
|---|---|---|
| Commits, and what is on prod | `LeastActionGitStatus` | Git, read live |
| Status of each commit, with counts | `LeastActionGitValidationStatus` | The three sources below, combined in `results.py` |
| Validations of one commit | `LeastActionGitValidationDetails` | Catalog and task history logs |
| Pipeline runs of each stage | The action named in the stage's `run_status` setting | The service |
| Jobs of one run | The run details action, found by name or by `run_status.details_action` | The service, then the kept copy |

`results.py` decides every status and knows no catalog or service, so its rules are tested with plain
data. `LeastActionGitStagingStart` creates a stage. The task `LeastActionGitMonitor` then checks
the branch every 5 minutes and creates or updates the validation tasks.

## Files

| File | Purpose |
|---|---|
| `stage.py` | Names and settings of beta and prod |
| `start.py` | Creates a stage's folders, settings and monitor task |
| `monitor.py`, `task_file.py` | Keep tasks the same as the files in Git |
| `git_repo.py`, `git_status.py` | Read commits and files |
| `validations.py` | Answers the two validation actions |
| `results.py` | Matches commits, runs and results |
| `task_history.py` | Reads validations and their past runs |
| `workflow_runs.py` | Reads a LeastAction workflow as a pipeline |
| `step_check.py` | Answers "is this step done?" for the wait check |
| `schedule.py` | Cron and time zones |
| `cache.py` | Keeps answers for some seconds |
| `../task/action/output_formats.py` | The `run_status` and `run_details` formats |
| `../task/action/job_copies.py` | Collects and serves the copies of jobs |
| `../task/action/sync_action_service.py` | Runs sync actions |

Dataform itself is only in `onboarding_setup/actions/Google/GCPDataformRun{Status,Details}.py`.

## Test it with real runs

`docker compose up -d --build` fills the Git tab of `sample_project_preview`: a Git server, dbt, Postgres and
validations, nothing mocked. See [dbt staging demo](../../../../docs/08-cicd/03-dbt-staging-demo.md).
`backend/setup_staging_demo.py` does this, and `git-demo/` holds the repository.

## Test it with a mocked service

You need Docker, Git and Python 3.9 or later. From the repository's root:

```bash
docker compose up -d --build
docker compose run --rm setup-helper
python3 backend/tests/demo/git_staging_demo.py
```

The script creates the project `git_staging_demo`, starts both stages and the project's scheduler,
and prints the page's address. Leave it running while you test. Ctrl+C stops it and the scheduler.

Wait about two minutes, then select **Refresh**. You should see:

| Commit | Beta | Prod |
|---|---|---|
| Change orders model | Run succeeded, 2 of 2 passed | Not deployed |
| Add order and customer validations | Included in the commit above | Run failed: the `customers` table failed, so `customers_check` is blocked. `orders_check` passed |
| Add orders model | Yesterday's run succeeded. No validation ran then | The same |

### What is mocked

| Part | Mocked? |
|---|---|
| Git repository, commits and branches | A real repository with sample content, served from your computer |
| Pipeline runs and tables | **Yes.** The script answers like the Dataform API. Nothing runs, and the tables do not exist |
| Result of each check | **Yes.** The operator `GitStagingDemoValidator` queries nothing and always passes |
| Reading runs and jobs, checking the format, creating tasks, waiting, running tasks, the page | No, this is the real code |

### Things to try

- **A new run:** in a second terminal, run the script with `--new-run`. It adds a successful run to
  both stages, so `customers_check` in prod can continue. Validations that already passed today
  need **Rerun**.
- **Other results:** edit `runs.json`; the script prints its path. States are Dataform's:
  `SUCCEEDED`, `FAILED`, `RUNNING`, `CANCELLED`.
- **A new commit:** commit to `beta` in the sample repository, then select **Sync now**.
- **A merge to prod:** run `git branch -f prod beta` in it, then **Sync now** and `--new-run`.
- **A squash merge or hotfix:** commit directly to `prod`. It appears below "No matching beta commit".
- **Another service:** copy the action's shape from the user guide and name it in the `beta_stage`
  config.

On a later day, use `--new-run` first: validations wait for a run of that day.

To start over, delete the project and the folder that holds `runs.json`.

### A large project

```bash
DEMO_PROJECT=git_staging_large python3 backend/tests/demo/git_staging_demo.py --jobs 5000 --validations 2000
```

This adds 5,000 tables to every run and 2,000 validations to each stage. The first import takes
some minutes. With `--no-scheduler` the page is filled but no validations are created or run.

Measured on a laptop (Docker with 12 CPUs and 7.7 GB), with 5,002 jobs in every run and 2,002
validations in each stage:

| What | Time |
|---|---|
| The page, idle | 2.5 to 3 seconds; the commits appear after about 1 second |
| The page, just after a restart | 7.5 seconds |
| The page, while thousands of validations run | 4 to 6 seconds |
| The first import by the monitor, both stages at once | 2 to 3 minutes |

Most of the page's time is the permission check of every single validation.

### Settings

Environment variables: `DEMO_APP_URL`, `DEMO_USERNAME`, `DEMO_PASSWORD`, `DEMO_PROJECT`,
`DEMO_GIT_PORT` (9418), `DEMO_API_PORT` (8899) and `DEMO_LISTEN` (127.0.0.1). On Linux, containers
cannot reach 127.0.0.1 of the host: set `DEMO_LISTEN` to the address of the Docker bridge, often
172.17.0.1, and make sure that `host.docker.internal` resolves in the backend and worker containers.

### Automated tests

```bash
cd backend && python -m pytest tests/unit/staging tests/unit/task
cd frontend && npm test
```

## Not tested yet

- Real Dataform and BigQuery projects.
- Private repositories and GitHub tokens.
- The Airflow example in the user guide.
- The dbt demo on Linux.
- The **Start** dialog, by hand in a browser. The demo starts stages through the API.

## Upgrading from an earlier version of this branch

Setup does not delete items. An installation that ran this branch before may still have the action
`LeastActionGitRunDetails`. It is not used any more and can be deleted. Own run status actions must
no longer return `steps` and `step_label`; the jobs belong in a run details action.
