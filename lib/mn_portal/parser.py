from __future__ import annotations

import html
import re
from typing import Any

from bs4 import BeautifulSoup

COUNTY_SUFFIX = re.compile(r"\s+County$", re.IGNORECASE)


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = html.unescape(value).strip()
    return cleaned or None


def county_key_from_name(name: str) -> str:
    base = COUNTY_SUFFIX.sub("", name).strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", base).strip("_")


def parse_counties_page(
    html_text: str,
    *,
    source_url: str,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html_text, "lxml")
    counties: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for anchor in soup.select("li > a[href]"):
        name = _clean_text(anchor.get_text(strip=True))
        if not name or not name.lower().endswith(" county"):
            continue

        website_url = _clean_text(anchor.get("href"))
        county_key = county_key_from_name(name)
        if county_key in seen_keys:
            continue
        seen_keys.add(county_key)

        counties.append(
            {
                "county_key": county_key,
                "name": name,
                "website_url": website_url,
                "source_url": source_url,
            }
        )

    counties.sort(key=lambda row: row["name"].lower())
    return counties
