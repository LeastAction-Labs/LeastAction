select
    payment_id,
    order_id,
    amount::numeric(12, 2) as amount,
    refunded::numeric(12, 2) as refunded
from {{ ref('raw_payments') }}
