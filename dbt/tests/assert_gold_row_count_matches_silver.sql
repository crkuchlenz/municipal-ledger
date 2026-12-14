-- Gold must not drop or duplicate transactions (masked rows stay, with amounts visible).
select
    (select count(*) from {{ ref('transaction_public') }}) as gold_rows,
    (select count(*) from {{ ref('transaction') }})    as silver_rows
where (select count(*) from {{ ref('transaction_public') }}) <> (select count(*) from {{ ref('transaction') }})
