select
    c.customer_id,
    c.name,
    c.country,
    count(o.order_id) as orders,
    min(o.ordered_on) as first_order_on
from {{ ref('stg_customers') }} c
left join {{ ref('stg_orders') }} o using (customer_id)
group by 1, 2, 3
