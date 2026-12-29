## Summary

<!-- What changed and why. Link the RC card, e.g. RC-05. -->

- RC card:
- What changed:

## Checks

<!-- Paste results. Do not paste secret values, raw private payee names, dumps or exports. -->

- [ ] `uv sync --frozen`
- [ ] `ruff check .` and `ruff format --check .`
- [ ] `sqlfluff lint` (dbt templater for `dbt/`, plain templater for `platform/`)
- [ ] `mypy`
- [ ] `pytest`
- [ ] `dbt build --threads 1` (when models, seeds or tests change)
- [ ] Row counts and signed amount sums reconcile by fiscal year (when data changes)
- [ ] Secret scan passes; no `.env`, dumps, backups or exports are committed

## Privacy and data

- [ ] No change to gold, exports or dashboard data, or ML Data Quality & Governance reviewed it for PII
- [ ] Masking still hides identity fields only and drops no rows

## Platform and operations

- [ ] No change on crkuchlenz-mint, or Charles's approval is recorded on this PR
- [ ] Backup taken before any migration (`platform/backup.sh`)
- [ ] Nothing is published, deployed or exposed beyond 127.0.0.1

## Review

- [ ] Reviewed by another agent (default: Municipal Ledger Data). No self-approval.
