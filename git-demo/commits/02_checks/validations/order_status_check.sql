/*
{
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "description": "Statuses are known and returns are normal.",
  "total_retries": 1000,
  "retry_interval": 5,
  "actions": {
    "pre_actions": [
      {
        "action_name": "LeastActionCheckRunStep",
        "action_variables": {
          "step": "stg_orders"
        }
      }
    ]
  }
}
*/
report_title: 'Order status, {{ staging }}'
output_table: '{{ schema }}.validation_reports'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Only known statuses'
    sql: "SELECT COUNT(*) AS unknown FROM {{ schema }}.stg_orders WHERE status NOT IN ('placed', 'shipped', 'returned')"
    severity: critical
    pass_condition: 'unknown == 0'

  - name: 'Few returns'
    sql: "SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'returned') / COUNT(*)) AS percent FROM {{ schema }}.stg_orders"
    severity: warning
    pass_condition: 'percent <= 20'
