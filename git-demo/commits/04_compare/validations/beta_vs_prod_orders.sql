/*
{
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "description": "Only in beta: a release must not lose orders or customers.",
  "stages": [
    "beta"
  ],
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
report_title: 'Beta compared with prod, {{ staging }}'
output_table: '{{ schema }}.validation_reports'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Same number of orders'
    sql: "SELECT ABS((SELECT COUNT(*) FROM shop_beta.orders) - (SELECT COUNT(*) FROM shop_prod.orders)) AS difference"
    severity: critical
    pass_condition: 'difference == 0'

  - name: 'Same customers'
    sql: "SELECT COUNT(*) AS missing FROM shop_prod.customers p LEFT JOIN shop_beta.customers b USING (customer_id) WHERE b.customer_id IS NULL"
    severity: critical
    pass_condition: 'missing == 0'
