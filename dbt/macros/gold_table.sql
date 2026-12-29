{#- gold_table: dbt-postgres table materialization with a fail-fast swap (ML Data lead, Dec 14 2026).
    Same steps as the default table materialization, except that just before the renames it runs
    SET LOCAL lock_timeout = '5s' and tries up to 3 times to take ACCESS EXCLUSIVE on the existing table.
    Each failed try ends after 5 s with lock_not_available (55P03) instead of queueing readers behind a waiting swap.
    After 3 failed tries it raises a clear error and the transaction rolls back, leaving the old table in place.
    Once the lock is held, the renames cannot wait. All API indexes are built on __dbt_tmp before the lock;
    inside the locked swap the old indexes are renamed to *__old and the new ones to their stable names. lock_timeout is reset afterwards so post-hooks are unaffected. -#}
{% materialization gold_table, adapter='postgres' %}

  {%- set existing_relation = load_cached_relation(this) -%}
  {%- set target_relation = this.incorporate(type='table') %}
  {%- set intermediate_relation = make_intermediate_relation(target_relation) -%}
  {%- set preexisting_intermediate_relation = load_cached_relation(intermediate_relation) -%}
  {%- set backup_relation_type = 'table' if existing_relation is none else existing_relation.type -%}
  {%- set backup_relation = make_backup_relation(target_relation, backup_relation_type) -%}
  {%- set preexisting_backup_relation = load_cached_relation(backup_relation) -%}
  {% set grant_config = config.get('grants') %}

  {{ drop_relation_if_exists(preexisting_intermediate_relation) }}
  {{ drop_relation_if_exists(preexisting_backup_relation) }}

  {{ run_hooks(pre_hooks, inside_transaction=False) }}

  -- `BEGIN` happens here:
  {{ run_hooks(pre_hooks, inside_transaction=True) }}

  {% call statement('main') -%}
    {{ get_create_table_as_sql(False, intermediate_relation, sql) }}
  {%- endcall %}

  {% do create_indexes(intermediate_relation) %}

  -- Build all API indexes on __dbt_tmp, under temporary names, BEFORE the swap (lead, Dec 14 2026).
  {% call statement('gold_indexes_on_tmp') %}
    {{ gold_api_build_indexes_on_tmp(intermediate_relation) }}
  {% endcall %}

  {% if existing_relation is not none %}
    {% set existing_relation = load_cached_relation(existing_relation) %}
    {% if existing_relation is not none %}
      {% call statement('gold_swap_lock') %}
        do $gold_swap$
        declare
          attempt int := 0;
        begin
          set local lock_timeout = '5s';
          loop
            attempt := attempt + 1;
            begin
              lock table {{ existing_relation }} in access exclusive mode;
              exit;
            exception when lock_not_available then
              raise warning 'gold swap: lock_timeout (55P03) on {{ existing_relation }}, attempt % of 3', attempt;
              if attempt >= 3 then
                raise exception 'gold swap failed: could not lock {{ existing_relation }} within 5s on 3 attempts because another session holds it (for example an open transaction that read gold). Old table left unchanged; rerun the build.'
                  using errcode = 'lock_not_available';
              end if;
            end;
          end loop;
        end
        $gold_swap$;
      {% endcall %}
      -- Still holding ACCESS EXCLUSIVE: move the old indexes' stable names out of the way.
      {% call statement('gold_rename_old_indexes') %}
        {{ gold_api_rename_old_indexes(existing_relation) }}
      {% endcall %}
      {{ adapter.rename_relation(existing_relation, backup_relation) }}
    {% endif %}
  {% endif %}

  {{ adapter.rename_relation(intermediate_relation, target_relation) }}

  -- Give the new table's indexes their stable names, still inside the swap transaction.
  {% call statement('gold_rename_new_indexes') %}
    {{ gold_api_rename_new_indexes(target_relation) }}
  {% endcall %}
  {% if existing_relation is not none %}set local lock_timeout = '0';{% endif %}

  {{ run_hooks(post_hooks, inside_transaction=True) }}

  {% set should_revoke = should_revoke(existing_relation, full_refresh_mode=True) %}
  {% do apply_grants(target_relation, grant_config, should_revoke=should_revoke) %}

  {% do persist_docs(target_relation, model) %}

  -- `COMMIT` happens here
  {{ adapter.commit() }}

  {{ drop_relation_if_exists(backup_relation) }}

  {{ run_hooks(post_hooks, inside_transaction=False) }}

  {{ return({'relations': [target_relation]}) }}
{% endmaterialization %}

{#- on-run-end: remove the retired gold.payment_public view if it is still there. No CASCADE. -#}
{% macro drop_retired_payment_public() %}
  {% if execute %}
    {% set rel = adapter.get_relation(database=target.database, schema=generate_schema_name('gold'), identifier='payment_public') %}
    {% if rel is not none %}
      {% do run_query('drop view if exists ' ~ rel.render()) %}
      {{ log('Dropped retired view ' ~ rel.render(), info=True) }}
    {% endif %}
  {% endif %}
{% endmacro %}
