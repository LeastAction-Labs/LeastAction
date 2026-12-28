select
    order_id,
    customer_id,
    ordered_on::date as ordered_on,
    status
from {{ ref('raw_orders') }}
