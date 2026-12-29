from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import dlt

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.mn_counties.source import build_source_from_env, mn_counties_source  # noqa: E402

FIXTURE_PATH = ROOT / "tests" / "fixtures" / "counties_page.html"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape Minnesota county websites and load into Postgres via dlt.",
    )
    parser.add_argument(
        "--destination",
        default=os.getenv("DLT_DESTINATION", "postgres"),
        help="dlt destination (default: postgres)",
    )
    parser.add_argument(
        "--dataset-name",
        default=os.getenv("DLT_DATASET_NAME", "reference"),
        help="Destination dataset/schema name",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Load from saved HTML fixture instead of live scrape",
    )
    parser.add_argument(
        "--request-delay",
        type=float,
        default=None,
        help="Seconds to wait between HTTP requests",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = parse_args()
    os.environ["DLT_DATASET_NAME"] = args.dataset_name

    if args.test:
        html_override = FIXTURE_PATH.read_text(encoding="utf-8")
        source = mn_counties_source(html_override=html_override)
        logging.info("Test mode: loading counties from fixture %s", FIXTURE_PATH)
    else:
        overrides: dict[str, object] = {}
        if args.request_delay is not None:
            overrides["request_delay_seconds"] = args.request_delay
        source = build_source_from_env(**overrides)

    pipeline = dlt.pipeline(
        pipeline_name="mn_counties",
        destination=args.destination,
        dataset_name=args.dataset_name,
    )
    load_info = pipeline.run(source.with_resources("counties"))
    print(load_info)


if __name__ == "__main__":
    main()
