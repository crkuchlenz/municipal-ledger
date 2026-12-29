from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
from pathlib import Path

import dlt

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.county_access.matrix_io import load_matrix, merge_survey_row, save_matrix  # noqa: E402
from lib.county_access.survey import CountyAccessSurvey, CountyInput  # noqa: E402
from pipelines.county_access_survey.source import (  # noqa: E402
    county_access_survey_source,
    load_counties_from_matrix,
    load_counties_from_postgres,
)

DEFAULT_MATRIX = ROOT / "docs" / "research" / "county_access_matrix.csv"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Survey MN county websites for financial data access channels and update the access matrix.",
    )
    parser.add_argument(
        "--matrix-path",
        type=Path,
        default=Path(os.getenv("COUNTY_ACCESS_MATRIX_PATH", DEFAULT_MATRIX)),
        help="Path to county_access_matrix.csv",
    )
    parser.add_argument(
        "--source",
        choices=("postgres", "matrix"),
        default=os.getenv("COUNTY_ACCESS_SOURCE", "postgres"),
        help="Where to load the county list (default: postgres reference.counties)",
    )
    parser.add_argument(
        "--county-key",
        action="append",
        dest="county_keys",
        help="Survey only these county_key values (repeatable)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Survey at most N counties (after filtering)",
    )
    parser.add_argument(
        "--request-delay",
        type=float,
        default=float(os.getenv("COUNTY_ACCESS_REQUEST_DELAY", "0.35")),
        help="Seconds between HTTP requests",
    )
    parser.add_argument(
        "--skip-external-probes",
        action="store_true",
        help="Only parse county homepages; do not probe GovQA/OpenGov/OpenFinance subdomains",
    )
    parser.add_argument(
        "--deep-probe",
        action="store_true",
        help="Try all known slug variants when probing GovQA/OpenGov (slower, more thorough)",
    )
    parser.add_argument(
        "--preserve-manual",
        action="store_true",
        help="Keep notes when research_status=verified_manual",
    )
    parser.add_argument(
        "--load-postgres",
        action="store_true",
        help="Also persist survey results to Postgres via dlt (reference.county_access_survey)",
    )
    parser.add_argument(
        "--destination",
        default=os.getenv("DLT_DESTINATION", "postgres"),
        help="dlt destination when --load-postgres is set",
    )
    parser.add_argument(
        "--dataset-name",
        default=os.getenv("DLT_DATASET_NAME", "reference"),
        help="Postgres schema for dlt loads",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print CSV to stdout instead of updating the matrix file",
    )
    return parser.parse_args()


def _select_counties(all_counties: list[CountyInput], args: argparse.Namespace) -> list[CountyInput]:
    selected = all_counties
    if args.county_keys:
        keys = set(args.county_keys)
        selected = [c for c in selected if c.county_key in keys]
    if args.limit is not None:
        selected = selected[: args.limit]
    return selected


def _load_counties(args: argparse.Namespace) -> list[CountyInput]:
    if args.source == "matrix":
        return load_counties_from_matrix(args.matrix_path)
    try:
        return load_counties_from_postgres()
    except Exception as exc:
        logging.warning("Postgres unavailable (%s); falling back to matrix file", exc)
        return load_counties_from_matrix(args.matrix_path)


def _write_matrix(
    *,
    matrix_path: Path,
    surveyed_rows: list[dict[str, str]],
    preserve_manual: bool,
) -> None:
    existing = load_matrix(matrix_path)
    merged_by_key = dict(existing)

    for row in surveyed_rows:
        county_key = row["county_key"]
        merged_by_key[county_key] = merge_survey_row(
            existing.get(county_key),
            row,
            preserve_manual=preserve_manual,
        )

    save_matrix(
        matrix_path,
        sorted(merged_by_key.values(), key=lambda r: r.get("name", "")),
    )


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = parse_args()

    counties = _select_counties(_load_counties(args), args)
    if not counties:
        raise SystemExit("No counties selected for survey.")

    logging.info("Surveying %s counties (source=%s)", len(counties), args.source)

    survey = CountyAccessSurvey(
        request_delay_seconds=args.request_delay,
        probe_external_portals=not args.skip_external_probes,
        deep_probe=args.deep_probe,
    )
    try:
        surveyed_rows = list(survey.survey_all(counties))
    finally:
        survey.close()

    if args.load_postgres:
        os.environ["DLT_DATASET_NAME"] = args.dataset_name
        pipeline = dlt.pipeline(
            pipeline_name="county_access_survey",
            destination=args.destination,
            dataset_name=args.dataset_name,
        )
        county_access_survey_source(
            counties,
            request_delay_seconds=args.request_delay,
            probe_external_portals=not args.skip_external_probes,
        )

        # Re-use surveyed rows via a one-shot generator to avoid double HTTP work.
        @dlt.resource(name="county_access_survey", write_disposition="merge", primary_key="county_key")
        def precomputed_rows():
            for row in surveyed_rows:
                yield {**row, "extracted_at": dlt.common.pendulum.now().isoformat()}

        load_info = pipeline.run(precomputed_rows())
        print(load_info)

    if args.dry_run:
        writer = csv.DictWriter(sys.stdout, fieldnames=surveyed_rows[0].keys())
        writer.writeheader()
        writer.writerows(surveyed_rows)
    else:
        _write_matrix(
            matrix_path=args.matrix_path,
            surveyed_rows=surveyed_rows,
            preserve_manual=args.preserve_manual,
        )
        logging.info("Updated matrix: %s (%s rows)", args.matrix_path, len(surveyed_rows))


if __name__ == "__main__":
    main()
