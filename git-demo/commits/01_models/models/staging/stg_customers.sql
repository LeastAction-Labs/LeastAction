select
    customer_id,
    name,
    lower(country) as country
from {{ ref('raw_customers') }}
