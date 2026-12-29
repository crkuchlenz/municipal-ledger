from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from typing import Any

import dlt

from lib.mn_portal.client import DEFAULT_BASE_URL, DEFAULT_COUNTIES_PATH, MnPortalClient
from lib.mn_portal.parser import parse_counties_page

logger = logging.getLogger(__name__)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return float(raw)


@dlt.source
def mn_counties_source(
    *,
    base_url: str = DEFAULT_BASE_URL,
    counties_path: str = DEFAULT_COUNTIES_PATH,
    request_delay_seconds: float = 1.0,
    html_override: str | None = None,
) -> Any:
    source_url = f"{base_url.rstrip('/')}{counties_path}"

    @dlt.resource(
        name="counties",
        write_disposition="merge",
        primary_key="county_key",
    )
    def counties() -> Iterator[dict[str, Any]]:
        if html_override is not None:
            html_text = html_override
        else:
            client = MnPortalClient(
                base_url=base_url,
                counties_path=counties_path,
                request_delay_seconds=request_delay_seconds,
            )
            try:
                html_text = client.fetch_counties_page()
            finally:
                client.close()

        parsed = parse_counties_page(html_text, source_url=source_url)
        logger.info("Parsed %s counties from %s", len(parsed), source_url)

        for county in parsed:
            yield {
                **county,
                "extracted_at": dlt.common.pendulum.now().isoformat(),
            }

    return counties


def build_source_from_env(**overrides: Any) -> Any:
    return mn_counties_source(
        base_url=overrides.get("base_url", os.getenv("MN_PORTAL_BASE_URL", DEFAULT_BASE_URL)),
        counties_path=overrides.get(
            "counties_path",
            os.getenv("MN_COUNTIES_PATH", DEFAULT_COUNTIES_PATH),
        ),
        request_delay_seconds=overrides.get(
            "request_delay_seconds",
            _env_float("MN_REQUEST_DELAY_SECONDS", 1.0),
        ),
        html_override=overrides.get("html_override"),
    )
