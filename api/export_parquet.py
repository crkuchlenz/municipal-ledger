"""Streaming Parquet export of gold.transaction_public (gold contract v1).

Reads ONLY gold.transaction_public as ml_api_ro, in one REPEATABLE READ READ ONLY snapshot, through a
server-side named cursor (bounded memory; each fetch keeps the transaction active, so the role's
5-second idle_in_transaction_session_timeout does not fire). Applies the same second-layer masking
guard as the API (api/app/masking.py), writes one Parquet file per fiscal year plus manifest.json to a
temporary directory, verifies the written files (schema, row counts, exact decimal sums, SHA-256), and
only then swaps the temporary directory into place. A failed export leaves the previous export intact.

The export is gated on a verified build-status file (see README), so ml_api_ro never needs access
beyond SELECT on gold.transaction_public.

    uv run python api/export_parquet.py --build-status data/exports/build_status.json

Connection: ML_API_DSN (never logged). Output: data/exports/ramsey/ (gitignored). Local only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import shutil
import sys
import uuid
from collections.abc import Iterable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.rows import dict_row

API_DIR = Path(__file__).resolve().parent
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app import masking  # noqa: E402

log = logging.getLogger("ml_export")

GOLD_RELATION = "gold.transaction_public"
CONTRACT_PATH = API_DIR / "gold_contract_v1.json"
DEFAULT_OUTPUT = API_DIR.parent / "data" / "exports" / "ramsey"
NULL_FY_DIR = "fiscal_year=__null__"
BATCH_ROWS = 50_000
MANIFEST_NAME = "manifest.json"
EXPORTER_VERSION = "1.0.0"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_GATE_REJECTED = 2
EXIT_PRIVACY = 3


class ExportError(Exception):
    """Export failed; the previous export (if any) is left intact."""


class GateRejected(ExportError):
    """The build-status gate refused the export."""


class PrivacyViolation(ExportError):
    """A row failed the masking guard after masking; nothing is published."""


# ---------------------------------------------------------------- contract
def load_contract(path: Path = CONTRACT_PATH) -> dict[str, Any]:
    contract: dict[str, Any] = json.loads(path.read_text())
    return contract


def gold_columns(contract: dict[str, Any]) -> list[str]:
    return [c["name"] for c in contract["columns"]]


def parquet_columns(contract: dict[str, Any]) -> list[str]:
    return list(contract["external_projection"]["parquet"]["columns"])


def arrow_schema(contract: dict[str, Any]) -> pa.Schema:
    fields = []
    for col in contract["columns"]:
        if not col["in_parquet"]:
            continue
        kind = col["parquet_type"]
        if kind == "string":
            typ: pa.DataType = pa.string()
        elif kind == "date32":
            typ = pa.date32()
        elif kind == "int32":
            typ = pa.int32()
        elif kind == "bool":
            typ = pa.bool_()
        elif kind == "decimal128(14,2)":
            typ = pa.decimal128(14, 2)
        elif kind == "list<string>":
            typ = pa.list_(pa.string())
        else:
            raise ExportError(f"unsupported parquet type {kind!r} for {col['name']}")
        fields.append(pa.field(col["name"], typ, nullable=True))
    return pa.schema(fields)


# ---------------------------------------------------------------- build-status gate
def _status_ok(value: Any, accepted: set[str]) -> bool:
    if isinstance(value, dict):
        value = value.get("status")
    return isinstance(value, str) and value.strip().lower() in accepted


def check_build_status(path: Path, contract: dict[str, Any]) -> dict[str, Any]:
    """Validate the build-status / build-manifest JSON. Returns approved public metadata.

    Required (schema ml-build-status-v1):
      status: "verified" | "passed"
      dbt_build: "success" (or {"status": "success"})
      privacy_checks: "passed" (or {"status": "passed"})
      contract_version: "1"
      fiscal_years: [{"fiscal_year": 2024, "complete": true}, ...]  (every entry complete)
    Optional: source, load_identifiers (object of approved identifiers), gold {row_count, amount_sum}.
    """
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        raise GateRejected(f"build-status file not found: {path}") from None
    except (OSError, ValueError) as exc:
        raise GateRejected(f"build-status file unreadable ({type(exc).__name__}): {path}") from None
    if not isinstance(raw, dict):
        raise GateRejected("build-status file must be a JSON object")
    problems: list[str] = []
    if not _status_ok(raw.get("status"), {"verified", "passed"}):
        problems.append("status is not 'verified' or 'passed'")
    if not _status_ok(raw.get("dbt_build"), {"success", "passed", "ok"}):
        problems.append("dbt_build is not successful")
    if not _status_ok(raw.get("privacy_checks"), {"passed", "success", "ok", "verified"}):
        problems.append("privacy_checks did not pass")
    if str(raw.get("contract_version", "")) != str(contract["contract_version"]):
        problems.append(f"contract_version is not {contract['contract_version']!r}")
    fys = raw.get("fiscal_years")
    entries: list[Any] = fys if isinstance(fys, list) else []
    if not entries:
        problems.append("fiscal_years is missing or empty")
    else:
        for entry in entries:
            if not isinstance(entry, dict) or "fiscal_year" not in entry:
                problems.append("fiscal_years entries must be objects with fiscal_year")
                break
            if entry.get("complete") is not True:
                problems.append(f"fiscal year {entry.get('fiscal_year')!r} is not complete")
    if problems:
        raise GateRejected("build-status gate rejected the export: " + "; ".join(problems))
    approved: dict[str, Any] = {
        "status": raw.get("status"),
        "contract_version": str(raw.get("contract_version")),
        "fiscal_years": [
            {"fiscal_year": e.get("fiscal_year"), "complete": True} for e in entries if isinstance(e, dict)
        ],
    }
    for key in ("source", "load_identifiers", "gold", "built_at", "build_id"):
        if key in raw:
            approved[key] = raw[key]
    return approved


# ---------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _money(value: Decimal | None) -> str:
    return "0.00" if value is None else f"{value:.2f}"


def partition_dir(fiscal_year: int | None) -> str:
    return NULL_FY_DIR if fiscal_year is None else f"fiscal_year={fiscal_year}"


class PartitionWriter:
    """Accumulates masked rows for one fiscal year and writes them in row groups."""

    def __init__(self, root: Path, fiscal_year: int | None, schema: pa.Schema, columns: list[str]):
        self.fiscal_year = fiscal_year
        self.schema = schema
        self.columns = columns
        self.dir = root / partition_dir(fiscal_year)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "part-00000.parquet"
        self.writer = pq.ParquetWriter(self.path, schema, compression="zstd")
        self.buffer: list[dict[str, Any]] = []
        self.rows = 0
        self.null_amounts = 0
        self.amount_sum = Decimal("0.00")

    def add(self, row: dict[str, Any]) -> None:
        self.buffer.append({c: row.get(c) for c in self.columns})
        self.rows += 1
        amount = row.get("amount")
        if amount is None:
            self.null_amounts += 1
        else:
            self.amount_sum += Decimal(amount)
        if len(self.buffer) >= BATCH_ROWS:
            self.flush()

    def flush(self) -> None:
        if self.buffer:
            self.writer.write_table(pa.Table.from_pylist(self.buffer, schema=self.schema))
            self.buffer = []

    def close(self) -> None:
        self.flush()
        self.writer.close()


# ---------------------------------------------------------------- database
def check_gold_contract(conn: psycopg.Connection[Any], contract: dict[str, Any]) -> None:
    rows = conn.execute(
        "SELECT column_name, data_type, numeric_precision, numeric_scale FROM information_schema.columns "
        "WHERE table_schema = 'gold' AND table_name = 'transaction_public'"
    ).fetchall()
    if not rows:
        raise ExportError(f"{GOLD_RELATION} does not exist")
    found = {r["column_name"]: r for r in rows}
    missing = [c for c in gold_columns(contract) if c not in found]
    if missing:
        raise ExportError(f"{GOLD_RELATION} is missing contract columns: {missing}")
    amount = found["amount"]
    if (amount["numeric_precision"], amount["numeric_scale"]) != (14, 2):
        raise ExportError("gold.transaction_public.amount is not numeric(14,2)")
    if found["transaction_date"]["data_type"] != "date":
        raise ExportError("gold.transaction_public.transaction_date is not date")


def stream_gold(conn: psycopg.Connection[Any], columns: list[str]) -> Iterator[dict[str, Any]]:
    select = ", ".join(f'"{c}"' for c in columns)
    with conn.cursor(name="ml_export_gold") as cur:
        cur.itersize = BATCH_ROWS
        cur.execute(f"SELECT {select} FROM {GOLD_RELATION}")
        while True:
            batch = cur.fetchmany(BATCH_ROWS)
            if not batch:
                break
            yield from batch


# ---------------------------------------------------------------- verification
def verify_export(root: Path, manifest: dict[str, Any], schema: pa.Schema) -> None:
    """Re-read every written file and check schema, counts, exact sums, SHA-256 and masking."""
    total_rows = 0
    total_sum = Decimal("0.00")
    for part in manifest["partitions"]:
        path = root / part["path"]
        if not path.is_file():
            raise ExportError(f"missing parquet file {part['path']}")
        if sha256_file(path) != part["sha256"]:
            raise ExportError(f"SHA-256 mismatch for {part['path']}")
        table = pq.read_table(path)
        if not table.schema.equals(schema, check_metadata=False):
            raise ExportError(f"schema mismatch in {part['path']}")
        if table.num_rows != part["row_count"]:
            raise ExportError(f"row count mismatch in {part['path']}")
        part_sum = Decimal("0.00")
        for row in table.to_pylist():
            if row["amount"] is not None:
                part_sum += row["amount"]
            problems = masking.masking_violations(row)
            if problems:
                raise PrivacyViolation(f"{part['path']}: {problems[0]}")
        if f"{part_sum:.2f}" != part["amount_sum"]:
            raise ExportError(f"amount sum mismatch in {part['path']}")
        total_rows += table.num_rows
        total_sum += part_sum
    if total_rows != manifest["row_count"] or f"{total_sum:.2f}" != manifest["amount_sum"]:
        raise ExportError("manifest totals do not match the written files")
    on_disk = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.parquet"))
    if on_disk != sorted(p["path"] for p in manifest["partitions"]):
        raise ExportError("unexpected parquet files in export directory")


def verify_published(root: Path) -> dict[str, Any]:
    """Verify an existing export directory against its manifest. Returns the manifest."""
    manifest: dict[str, Any] = json.loads((root / MANIFEST_NAME).read_text())
    verify_export(root, manifest, arrow_schema(load_contract()))
    return manifest


# ---------------------------------------------------------------- swap
def restore_interrupted_swap(dest: Path) -> None:
    """If a previous swap died after moving dest aside, put the backup back."""
    if dest.exists():
        return
    backups = sorted(dest.parent.glob(f".{dest.name}.previous-*"))
    if backups:
        os.replace(backups[-1], dest)


def swap_into_place(tmp: Path, dest: Path) -> None:
    """Atomically replace dest with tmp (same filesystem). Restores the previous dest on failure."""
    restore_interrupted_swap(dest)
    backup = dest.parent / f".{dest.name}.previous-{uuid.uuid4().hex}"
    had_previous = dest.exists()
    if had_previous:
        os.replace(dest, backup)
    try:
        os.replace(tmp, dest)
    except OSError:
        if had_previous and backup.exists() and not dest.exists():
            os.replace(backup, dest)
        raise
    if had_previous:
        shutil.rmtree(backup, ignore_errors=True)


# ---------------------------------------------------------------- export
def export(
    dsn: str,
    build_status: Path,
    output: Path = DEFAULT_OUTPUT,
    contract_path: Path = CONTRACT_PATH,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    contract = load_contract(contract_path)
    approved = check_build_status(build_status, contract)
    schema = arrow_schema(contract)
    columns = parquet_columns(contract)
    read_columns = gold_columns(contract)

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    restore_interrupted_swap(output)
    tmp = output.parent / f".{output.name}.tmp-{uuid.uuid4().hex}"
    tmp.mkdir(parents=True)
    writers: dict[int | None, PartitionWriter] = {}
    snapshot_id: str | None = None
    try:
        with psycopg.connect(dsn, row_factory=dict_row) as conn:
            conn.read_only = True
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            # ml_api_ro defaults to a 5s idle-in-transaction timeout. Masking and Parquet writes
            # happen in Python between fetches, so raise the session timeout for this batch job.
            conn.execute("SET idle_in_transaction_session_timeout = '30min'")
            snap = conn.execute(
                "SELECT pg_current_snapshot()::text AS s, current_setting('transaction_isolation') AS iso, "
                "current_setting('transaction_read_only') AS ro"
            ).fetchone()
            assert snap is not None
            if snap["iso"] != "repeatable read" or snap["ro"] != "on":
                raise ExportError("could not open a repeatable-read read-only snapshot")
            snapshot_id = snap["s"]
            check_gold_contract(conn, contract)
            for raw in stream_gold(conn, read_columns):
                row = masking.mask_row(raw)
                row.pop("payee_alias_id", None)  # never exported (gold contract v1 decision)
                problems = masking.masking_violations(row)
                if problems:
                    raise PrivacyViolation(f"row failed masking guard: {problems[0]}")
                fy = row.get("fiscal_year")
                writer = writers.get(fy)
                if writer is None:
                    writer = writers[fy] = PartitionWriter(tmp, fy, schema, columns)
                writer.add(row)
            conn.rollback()

        partitions = []
        for fy in sorted(writers, key=lambda v: (v is None, v or 0)):
            w = writers[fy]
            w.close()
            partitions.append(
                {
                    "fiscal_year": fy,
                    "path": f"{partition_dir(fy)}/part-00000.parquet",
                    "row_count": w.rows,
                    "null_amount_rows": w.null_amounts,
                    "amount_sum": _money(w.amount_sum),
                    "sha256": sha256_file(w.path),
                    "bytes": w.path.stat().st_size,
                }
            )
        exported_at = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC).replace(microsecond=0)
        total_sum = sum((w.amount_sum for w in writers.values()), Decimal("0.00"))
        manifest: dict[str, Any] = {
            "manifest_version": "1",
            "contract_id": contract["contract_id"],
            "contract_version": str(contract["contract_version"]),
            "exporter_version": EXPORTER_VERSION,
            "source": GOLD_RELATION,
            "exported_at": exported_at.isoformat().replace("+00:00", "Z"),
            "snapshot": {"isolation": "repeatable read", "read_only": True, "pg_snapshot": snapshot_id},
            "load_identifiers": approved.get("load_identifiers", {}),
            "build_status": approved,
            "columns": columns,
            "omitted_columns": ["payee_alias_id"],
            "row_count": sum(w.rows for w in writers.values()),
            "null_amount_rows": sum(w.null_amounts for w in writers.values()),
            "amount_sum": _money(total_sum),
            "partitions": partitions,
        }

        # Reconcile with the build-status file when it carries gold totals.
        gold = approved.get("gold")
        if isinstance(gold, dict):
            if "row_count" in gold and int(gold["row_count"]) != manifest["row_count"]:
                raise ExportError("row count does not match the build-status gold row_count")
            if "amount_sum" in gold and f"{Decimal(str(gold['amount_sum'])):.2f}" != manifest["amount_sum"]:
                raise ExportError("amount sum does not match the build-status gold amount_sum")
        expected_fys = {e["fiscal_year"] for e in approved["fiscal_years"]}
        actual_fys = {p["fiscal_year"] for p in partitions}
        extra = {fy for fy in actual_fys if fy is not None} - expected_fys
        missing = expected_fys - actual_fys
        if extra:
            raise ExportError(
                "gold has fiscal years not listed in the build-status file: "
                f"{sorted(extra, key=lambda v: (v is None, v or 0))}"
            )
        if missing:
            raise ExportError(
                "build-status file lists fiscal years that gold does not contain: "
                f"{sorted(missing, key=lambda v: (v is None, v or 0))}"
            )

        (tmp / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2) + "\n")
        verify_export(tmp, manifest, schema)
        swap_into_place(tmp, output)
        return manifest
    except BaseException:
        for w in writers.values():
            try:
                w.close()
            except Exception:  # noqa: BLE001 - best effort cleanup
                pass
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export gold.transaction_public to partitioned Parquet.")
    gate = parser.add_mutually_exclusive_group(required=True)
    gate.add_argument("--build-status", type=Path, help="verified build-status JSON (schema ml-build-status-v1)")
    gate.add_argument("--build-manifest", type=Path, help="alias of --build-status")
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT, help="export directory (default data/exports/ramsey)"
    )
    parser.add_argument("--contract", type=Path, default=CONTRACT_PATH)
    parser.add_argument("--verify-only", action="store_true", help="verify the existing export and exit")
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.verify_only:
        try:
            manifest = verify_published(args.output)
        except (ExportError, OSError, ValueError) as exc:
            log.error("verify failed: %s", exc)
            return EXIT_PRIVACY if isinstance(exc, PrivacyViolation) else EXIT_FAILED
        log.info("export verified: rows=%d partitions=%d", manifest["row_count"], len(manifest["partitions"]))
        return EXIT_OK

    dsn = os.environ.get("ML_API_DSN")
    if not dsn:
        log.error("ML_API_DSN is not set")
        return EXIT_FAILED
    try:
        manifest = export(dsn, args.build_status or args.build_manifest, args.output, args.contract)
    except GateRejected as exc:
        log.error("%s", exc)
        return EXIT_GATE_REJECTED
    except PrivacyViolation as exc:
        log.error("privacy guard: %s", exc)
        return EXIT_PRIVACY
    except ExportError as exc:
        log.error("export failed: %s", exc)
        return EXIT_FAILED
    except psycopg.Error as exc:
        # Never log the DSN or row data: only the exception class and SQLSTATE.
        log.error("database error: %s sqlstate=%s", type(exc).__name__, getattr(exc, "sqlstate", None) or "-")
        return EXIT_FAILED
    log.info(
        "export complete: rows=%d partitions=%d amount_sum=%s",
        manifest["row_count"],
        len(manifest["partitions"]),
        manifest["amount_sum"],
    )
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
