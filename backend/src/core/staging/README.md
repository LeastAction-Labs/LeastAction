# Project staging (the Git tab)

What this module does, why it is built this way, and how to test it without Google Cloud.
For how to use the page, see [Project staging page](../../../../docs/08-cicd/02-project-staging-page.md).

## What it is for

A pipeline such as Dataform runs in Google Cloud on its own schedule, from one Git repository with
a beta and a prod branch. Before, nothing showed whether a given commit had run, and whether the
data was checked after that run. The Git tab, the first tab of a project, shows both per commit:

    commit -> beta run -> validations -> merged to prod -> prod run -> validations

## Decisions, and why

| Decision | Why |
|---|---|
| LeastAction does not start pipeline runs | The service's own schedule stays in charge |
| Core knows no service. Each service is one action that returns the `run_status` format | The page also has to work for dbt, Airflow and others. No service may be hardcoded here |
| The API checks the format, and the page calls the action directly | The page can rely on the data whoever wrote the action |
| Sync actions (`POST /api/v1/action/sync`) | The page needs an answer at once, without a task or a worker |
| Validations are normal tasks, made from files in Git | Any operator works, and history, retries and alerts already exist |
| A validation waits for its step with `LeastActionCheckRunStep` | It must not check data from before the run |
| A result counts only if it ran after its step finished and before the next scheduled run | Otherwise an old result would show a new commit as passed |
| A normal merge to prod is recommended | A squash merge creates a commit that beta does not have, so it can only be ordered by time |

## How the page gets its data

| Data | Action | Source |
|---|---|---|
| Commits, and what is on prod | `LeastActionGitStatus` | Git, read live |
| Settings, validations and their results | `LeastActionGitRunDetails` | Catalog and task history logs |
| Pipeline runs of each stage | The action named in the stage's `run_status` setting | The service, read live |

The browser combines them in `frontend/src/components/browse/GitTab/logic.ts`, which decides every
status. `LeastActionGitStagingStart` creates a stage. The task `LeastActionGitMonitor` then checks
the branch every 5 minutes and creates or updates the validation tasks.

## Files

| File | Purpose |
|---|---|
| `stage.py` | Names and settings of beta and prod |
| `start.py` | Creates a stage's folders, settings and monitor task |
| `monitor.py`, `task_file.py` | Keep tasks the same as the files in Git |
| `git_repo.py`, `git_status.py` | Read commits and files |
| `run_details.py` | Reads validations and their past runs |
| `step_check.py` | Answers "is this step done?" for the wait check |
| `schedule.py` | Cron and time zones |
| `../task/action/output_formats.py` | The `run_status` format |
| `../task/action/sync_action_service.py` | Runs sync actions |

Dataform itself is only in `onboarding_setup/actions/Google/GCPDataformRunStatus.py`.

## Test it with sample data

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
| Reading runs, checking the format, creating tasks, waiting, running tasks, the page | No, this is the real code |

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
- The **Start** dialog, by hand in a browser. The demo starts stages through the API.

## Ideas for the page

- Say where a commit failed ("Failed in prod"), and why a validation did not run.
- Show commits that share a run as one group.
