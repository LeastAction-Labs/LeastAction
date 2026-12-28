/*
{
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "description": "Daily revenue adds up to the payments minus refunds.",
  "total_retries": 1000,
  "retry_interval": 5,
  "actions": {
    "pre_actions": [
      {
        "action_name": "LeastActionCheckRunStep",
        "action_variables": {
          "step": "daily_revenue"
        }
      }
    ]
  }
}
*/
report_title: 'Daily revenue, {{ staging }}'
output_table: '{{ schema }}.validation_reports'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Every day has orders'
    sql: "SELECT COUNT(*) AS empty_days FROM {{ schema }}.daily_revenue WHERE orders = 0"
    severity: critical
    pass_condition: 'empty_days == 0'

  - name: 'Revenue matches the payments'
    sql: "SELECT ABS((SELECT SUM(revenue) FROM {{ schema }}.daily_revenue) - (SELECT SUM(amount - refunded) FROM {{ schema }}.stg_payments)) AS difference"
    severity: critical
    pass_condition: 'difference < 0.01'

  - name: 'No negative day'
    sql: "SELECT COUNT(*) AS negative_days FROM {{ schema }}.daily_revenue WHERE revenue < 0"
    severity: critical
    pass_condition: 'negative_days == 0'
