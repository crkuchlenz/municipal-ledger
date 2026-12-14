-- DEPRECATED alias of gold.transaction_public, kept so ML API keeps working during the rename.
-- Drop once ML API reads gold.transaction_public.

{{ config(materialized='view') }}

select * from {{ ref('transaction_public') }}
