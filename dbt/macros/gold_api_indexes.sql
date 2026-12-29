{#- API indexes for gold.transaction_public (ML Data lead request, Dec 14 2026; spec in api/SMOKE_RESULTS_2026-12-14.md).
    Built by the gold_table materialization (macros/gold_table.sql) on the intermediate __dbt_tmp table BEFORE the swap,
    under temporary names (<name>__new). Inside the locked swap transaction the old table's indexes are renamed to
    <name>__old, and after tmp is renamed into place the __new indexes get the stable names. So the live table never
    exists, even briefly inside the transaction, without its indexes, and no name clashes occur.
    Every keyset index ends with ((transaction_date IS NULL), transaction_date DESC, transaction_id DESC).
    The trigram index is built only when pg_trgm is installed, with gin_trgm_ops qualified by the extension's schema. -#}
{% macro gold_api_index_names() %}
  {{ return(['gold_tp_keyset_idx', 'gold_tp_type_keyset_idx', 'gold_tp_fy_keyset_idx', 'gold_tp_unit_keyset_idx', 'gold_tp_amount_idx', 'gold_tp_payee_name_trgm_idx']) }}
{% endmacro %}

{#- Create all indexes on the intermediate relation, named <stable name>__new. -#}
{% macro gold_api_build_indexes_on_tmp(tmp_relation) %}
  set local max_parallel_maintenance_workers = 0;
  create index gold_tp_keyset_idx__new on {{ tmp_relation }} ((transaction_date IS NULL), transaction_date DESC, transaction_id DESC);
  create index gold_tp_type_keyset_idx__new on {{ tmp_relation }} (transaction_type, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC);
  create index gold_tp_fy_keyset_idx__new on {{ tmp_relation }} (fiscal_year, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC);
  create index gold_tp_unit_keyset_idx__new on {{ tmp_relation }} (government_unit_id, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC);
  create index gold_tp_amount_idx__new on {{ tmp_relation }} (amount);
  do $gold_trgm$
  declare
    trgm_schema text;
  begin
    select n.nspname into trgm_schema
    from pg_extension e join pg_namespace n on n.oid = e.extnamespace
    where e.extname = 'pg_trgm';
    if trgm_schema is not null then
      execute format('create index gold_tp_payee_name_trgm_idx__new on {{ tmp_relation }} using gin (payee_name %I.gin_trgm_ops)', trgm_schema);
    else
      raise notice 'pg_trgm not installed: skipping gold_tp_payee_name_trgm_idx';
    end if;
  end
  $gold_trgm$;
{% endmacro %}

{#- Inside the swap transaction, after locking: rename the live table's stable-named indexes to <name>__old. -#}
{% macro gold_api_rename_old_indexes(live_relation) %}
  do $gold_idx_old$
  declare r record;
  begin
    for r in
      select i.relname
      from pg_index x join pg_class i on i.oid = x.indexrelid
      where x.indrelid = '{{ live_relation }}'::regclass
        and i.relname in ({% for n in gold_api_index_names() %}'{{ n }}'{{ ', ' if not loop.last }}{% endfor %})
    loop
      execute format('alter index %I.%I rename to %I', '{{ live_relation.schema }}', r.relname, r.relname || '__old');
    end loop;
  end
  $gold_idx_old$;
{% endmacro %}

{#- Inside the swap transaction, after tmp is renamed into place: give the __new indexes their stable names. -#}
{% macro gold_api_rename_new_indexes(live_relation) %}
  do $gold_idx_new$
  declare r record;
  begin
    for r in
      select i.relname
      from pg_index x join pg_class i on i.oid = x.indexrelid
      where x.indrelid = '{{ live_relation }}'::regclass
        and i.relname like '%\_\_new'
    loop
      execute format('alter index %I.%I rename to %I', '{{ live_relation.schema }}', r.relname, left(r.relname, length(r.relname) - 5));
    end loop;
  end
  $gold_idx_new$;
{% endmacro %}
