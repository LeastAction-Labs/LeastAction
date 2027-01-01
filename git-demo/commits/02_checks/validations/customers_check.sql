/*
{
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "description": "Customers are complete and unique.",
  "total_retries": 1000,
  "retry_interval": 5,
  "actions": {
    "pre_actions": [
      {
        "action_name": "LeastActionCheckRunStep",
        "action_variables": {
          "step": "customers"
        }
      }
    ]
  }
}
*/
report_title: 'Customers, {{ staging }}'
output_table: '{{ schema }}.validation_reports'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Has rows'
    sql: "SELECT COUNT(*) AS rows FROM {{ schema }}.customers"
    severity: critical
    pass_condition: 'rows > 0'

  - name: 'No customer twice'
    sql: "SELECT COUNT(*) - COUNT(DISTINCT customer_id) AS doubles FROM {{ schema }}.customers"
    severity: critical
    pass_condition: 'doubles == 0'

  - name: 'Every customer has a country'
    sql: "SELECT COUNT(*) AS missing FROM {{ schema }}.customers WHERE country IS NULL"
    severity: critical
    pass_condition: 'missing == 0'
