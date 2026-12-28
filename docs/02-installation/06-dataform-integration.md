# **Dataform Integration**

Show the runs of Google Dataform on the [project staging page](../08-cicd/02-project-staging-page.md). LeastAction only reads from Dataform. Your Dataform schedules stay in Google Cloud.

## **1. Create a service account**

Do this in each Google Cloud project that runs Dataform, so once for beta and once for prod.

1. Create a service account.
2. Give it the role **Dataform Viewer** (`roles/dataform.viewer`). It needs no other role for this.
3. Create a JSON key.

## **2. Create the connections**

Create one connection for each stage, for example `dataform_beta` and `dataform_prod`, from the `Dataform` connection:

| Field | Value |
|---|---|
| `service_account_json` | The content of the JSON key |
| `project_id` | The Google Cloud project |
| `location` | The repository's location, for example `us-central1` |
| `repository` | The Dataform repository's name |

## **3. Start the stage**

On the project's **Git** tab select **Start**. Choose `GCPDataformRunStatus` as the run status action and the stage's connection.

If the repository has more than one scheduled workflow configuration, name the one to follow in the stage's config (`beta_stage`):

```json
"run_status": {
  "action": "GCPDataformRunStatus",
  "connection": "dataform_beta",
  "variables": { "workflow_config": "daily" }
}
```

## **4. Validate BigQuery tables**

`GCPBigQueryValidatorSQL` runs SQL checks and saves a report. Its service account needs **BigQuery Job User** on the project and **BigQuery Data Viewer** on the datasets.

```sql
/*
{
  "name": "orders_check",
  "operator_name": "GCPBigQueryValidatorSQL",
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
report_title: 'Orders'
output_parent_laui: '{{ report_folder }}'
queries:
  - name: 'Orders are loaded'
    sql: "SELECT COUNT(*) AS orders FROM `{{ gcp_project }}.analytics.orders`"
    severity: critical
    pass_condition: 'orders > 0'
```

Steps are tables, named `dataset.table`. To use `{{ gcp_project }}`, add it to `parameters` in the config of each stage.

## **How runs are matched**

- The commit is the one that Dataform compiled for the run.
- **Not compiled yet** means that the release configuration has not compiled the commit.
- A run started by hand is shown, but does not let validations continue.
