select
    o.order_id,
    o.customer_id,
    c.country,
    o.ordered_on,
    o.status
from {{ ref('stg_orders') }} o
join {{ ref('stg_customers') }} c using (customer_id)
