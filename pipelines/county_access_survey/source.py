from __future__ import annotations

import csv
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import dlt

from lib.county_access.survey import CountyAccessSurvey, CountyInput


def _pg_connection_kwargs() -> dict[str, Any]:
    return {
        "host": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__HOST", "localhost"),
        "port": int(os.getenv("DESTINATION__POSTGRES__CREDENTIALS__PORT", "5433")),
        "dbname": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__DATABASE", "municipal_ledger"),
        "user": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__USERNAME", "municipal_ledger"),
        "password": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__PASSWORD", "municipal_ledger"),
    }


def load_counties_from_postgres() -> list[CountyInput]:
    import psycopg2

    dataset = os.getenv("DLT_DATASET_NAME", "reference")
    connection = psycopg2.connect(**_pg_connection_kwargs())
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT county_key, name, website_url
                FROM {dataset}.counties
                ORDER BY name
                """
            )
            rows = cursor.fetchall()
    finally:
        connection.close()

    return [CountyInput(county_key=r[0], name=r[1], website_url=r[2]) for r in rows]


def load_counties_from_matrix(matrix_path: Path) -> list[CountyInput]:
    counties: list[CountyInput] = []
    with matrix_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("county_key") and row.get("website_url"):
                counties.append(
                    CountyInput(
                        county_key=row["county_key"],
                        name=row.get("name", row["county_key"]),
                        website_url=row["website_url"],
                    )
                )
    return counties


@dlt.source
def county_access_survey_source(
    counties: list[CountyInput],
    *,
    request_delay_seconds: float = 0.35,
    probe_external_portals: bool = True,
) -> Any:
    @dlt.resource(
        name="county_access_survey",
        write_disposition="merge",
        primary_key="county_key",
    )
    def county_access_survey() -> Iterator[dict[str, Any]]:
        survey = CountyAccessSurvey(
            request_delay_seconds=request_delay_seconds,
            probe_external_portals=probe_external_portals,
        )
        try:
            for row in survey.survey_all(counties):
                yield {
                    **row,
                    "extracted_at": dlt.common.pendulum.now().isoformat(),
                }
        finally:
            survey.close()

    return county_access_survey
