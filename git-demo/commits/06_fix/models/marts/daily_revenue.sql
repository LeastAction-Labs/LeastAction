select
    o.ordered_on,
    count(distinct o.order_id) as orders,
    sum(p.amount - p.refunded) as revenue
from {{ ref('orders') }} o
join {{ ref('stg_payments') }} p using (order_id)
group by 1
