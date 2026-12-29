-- No salted hash or other payee identifier columns in gold (lead decision: silver only).
select column_name
from information_schema.columns
where
    table_schema = 'gold'
    and (column_name like '%hash%' or column_name like '%public_id%')
