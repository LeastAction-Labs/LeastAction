with refunds as (
    select o.ordered_on, sum(p.refunded) as refunded
    from {{ ref('orders') }} o
    join {{ ref('stg_payments') }} p using (order_id)
    group by 1
)

select
    o.ordered_on,
    count(distinct o.order_id) as orders,
    sum(p.amount - r.refunded) as revenue
from {{ ref('orders') }} o
join {{ ref('stg_payments') }} p using (order_id)
join refunds r using (ordered_on)
group by 1
