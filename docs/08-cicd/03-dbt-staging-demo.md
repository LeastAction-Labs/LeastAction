# **dbt Staging Demo**

A complete example of the [project staging page](02-project-staging-page.md). LeastAction builds a small dbt project from Git for beta and prod, and validates the tables after each run. Nothing is simulated: the commits, dbt runs, tables and checks are real, and everything runs in Docker on your computer.

## **Open it**

```bash
docker compose up -d --build
```

On a new installation, setup adds the demo to the project `sample_project_preview`, next to the other samples, and starts the project's scheduler. Sign in at `http://localhost:8080`, open the project and select the **Git** tab.

If you update an older installation, start the scheduler yourself on the project's **Scheduler** tab. This also runs the other sample workflows, including the runs they missed.

The first run starts at once and takes a few minutes with its validations.

You should see the two newest commits as **Failed in beta** and the older ones as **Validated in prod**. The failure is part of the demo.

## **Try it**

**1. Find the problem.** The commit "Take refunds off the daily revenue" was built without an error: all 7 jobs are done. But a validation failed. Select **5 passed · 1 failed** next to that commit and open `revenue_check`: revenue does not match the payments, and some days are negative.

**2. Commit the fix to beta.**

```bash
docker compose exec git-demo demo fix
```

Select **Sync now** in the Beta box and then **Refresh**. The new commit is **Waiting for a run in beta**. The next hourly run builds it, and then it becomes **Validated in beta**.

**3. Release it to prod.**

```bash
docker compose exec git-demo demo release
```

This merges beta into prod. After the next hourly run and its validations, the commits become **Validated in prod**.

`docker compose exec git-demo demo log` shows the commits of both branches.

## **What is in it**

| Part | What it is |
|---|---|
| `git-demo` | A Git server with the repository `shop`, with the branches `beta` and `prod`. It is only reachable inside Docker |
| Workflows `shop_beta` and `shop_prod` | One task for each dbt model, seven in all, with the operator `DBTRunModel`. They run every hour |
| `dbt-demo` | The dbt server. It builds each run from the newest commit of the branch when the run starts, so all jobs of a run use the same commit |
| `postgres-demo` | The warehouse, with the schemas `shop_beta` and `shop_prod` |
| Workflows `beta_validations` and `prod_validations` | The validations. The monitor creates them from the `validations` folder of the repository, with the operator `PostgresqlValidatorSQL` |
| `LeastActionWorkflowRunStatus`, `LeastActionWorkflowRunDetails` | Report the runs and jobs of the two workflows to the page |

`beta_vs_prod_orders` compares beta with prod, so it exists only in beta: its header has `"stages": ["beta"]`.

## **Use your own dbt project**

The dbt server builds from Git if `DBT_GIT_REPO_URL` is set on it. Tasks then choose the branch and the schema in the payload of `DBTRunModel`:

```json
{ "model": "orders", "git_branch": "beta", "schema": "shop_beta" }
```

The repository is a setting of the server, so that a task cannot make it run code from another place. Without `git_branch`, tasks use the dbt project on the server as before.

Then put the tasks of each stage in a workflow and [name it in the stage settings](02-project-staging-page.md#use-a-leastaction-workflow).

## **Turn it off**

The demo runs 14 small dbt jobs every hour. To remove it, delete these workflows of the project: `shop_beta` and `shop_prod` in the folder `workflow`, and `beta_validations`, `beta_monitor`, `prod_validations` and `prod_monitor`. Setup does not create a deleted demo again while its workflows are in the trash. The Git tab is then free for your own repository.

To never create it, set `DBT_STAGING_DEMO=false` in `.env` before the first start. The blue-green production setup does not create it.
