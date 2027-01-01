/*
{
  "operator_name": "PostgresqlValidatorSQL",
  "connection_name": "warehouse",
  "description": "Payments belong to orders and refunds are plausible.",
  "total_retries": 1000,
  "retry_interval": 5,
  "actions": {
    "pre_actions": [
      {
        "action_name": "LeastActionCheckRunStep",
        "action_variables": {
          "step": "stg_payments"
        }
      }
    ]
  }
}
*/
report_title: 'Payments, {{ staging }}'
output_table: '{{ schema }}.validation_reports'
output_parent_laui: '{{ report_folder }}'

queries:
  - name: 'Every payment has an order'
    sql: "SELECT COUNT(*) AS orphans FROM {{ schema }}.stg_payments p LEFT JOIN {{ schema }}.stg_orders o USING (order_id) WHERE o.order_id IS NULL"
    severity: critical
    pass_condition: 'orphans == 0'

  - name: 'No refund above its payment'
    sql: "SELECT COUNT(*) AS too_high FROM {{ schema }}.stg_payments WHERE refunded > amount"
    severity: critical
    pass_condition: 'too_high == 0'
