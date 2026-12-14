from __future__ import annotations

from pathlib import Path

import pytest

from lib.mn_portal.parser import county_key_from_name, parse_counties_page

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "counties_page.html"
SOURCE_URL = "https://mn.gov/portal/government/local/counties"
EXPECTED_COUNT = 87


def test_county_key_from_name() -> None:
    assert county_key_from_name("Aitkin County") == "aitkin"
    assert county_key_from_name("Big Stone County") == "big_stone"
    assert county_key_from_name("Otter Tail County") == "otter_tail"


def test_parse_counties_page_fixture() -> None:
    html_text = FIXTURE_PATH.read_text(encoding="utf-8")
    counties = parse_counties_page(html_text, source_url=SOURCE_URL)

    assert len(counties) == EXPECTED_COUNT
    assert len({row["county_key"] for row in counties}) == EXPECTED_COUNT
    assert all(row["name"].endswith(" County") for row in counties)
    assert all(row["website_url"].startswith("http") for row in counties)
    assert all(row["source_url"] == SOURCE_URL for row in counties)

    aitkin = next(row for row in counties if row["county_key"] == "aitkin")
    assert aitkin["name"] == "Aitkin County"
    assert aitkin["website_url"] == "http://www.co.aitkin.mn.us/"


def test_parse_counties_page_empty_html() -> None:
    assert parse_counties_page("<html></html>", source_url=SOURCE_URL) == []


@pytest.mark.parametrize(
    "name,expected",
    [
        ("Aitkin County", "aitkin"),
        ("Blue Earth County", "blue_earth"),
        ("Yellow Medicine County", "yellow_medicine"),
    ],
)
def test_county_key_parametrized(name: str, expected: str) -> None:
    assert county_key_from_name(name) == expected
