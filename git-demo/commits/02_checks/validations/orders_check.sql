/*
{
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "description": "Every raw order arrives exactly once.",
  "total_retries": 1000,
  "retry_interval": 5,
  "actions": {
    "pre_actions": [
      {
        "action_name": "LeastActionCheckRunStep",
        "action_variables": {
          "step": "orders"
        }
      }
    ]
  }
}
*/
report_title: 'Orders, {{ staging }}'
output_table: '{{ schema }}.validation_reports'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Has rows'
    sql: "SELECT COUNT(*) AS rows FROM {{ schema }}.orders"
    severity: critical
    pass_condition: 'rows > 0'

  - name: 'No order twice'
    sql: "SELECT COUNT(*) - COUNT(DISTINCT order_id) AS doubles FROM {{ schema }}.orders"
    severity: critical
    pass_condition: 'doubles == 0'

  - name: 'No order is lost'
    sql: "SELECT (SELECT COUNT(*) FROM {{ schema }}.raw_orders) - (SELECT COUNT(*) FROM {{ schema }}.orders) AS lost"
    severity: critical
    pass_condition: 'lost == 0'
