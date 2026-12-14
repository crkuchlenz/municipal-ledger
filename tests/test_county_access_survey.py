from __future__ import annotations

from pathlib import Path

from lib.county_access.classifier import classify_access_tier, transaction_export_known
from lib.county_access.matrix_io import merge_survey_row
from lib.county_access.signals import SiteSignals, is_govqa_portal, is_opengov_portal, parse_homepage_signals
from lib.county_access.slugs import slug_variants


def test_slug_variants_st_louis():
    slugs = slug_variants("st_louis")
    assert slugs[0] == "stlouis"
    assert "stlouiscountymn" in slugs


def test_parse_homepage_hennepin_fixture():
    fixture = Path(__file__).parent / "fixtures" / "county_homepage_hennepin.html"
    html = fixture.read_text(encoding="utf-8")
    signals = parse_homepage_signals("https://www.hennepin.us/", html)
    assert signals.govqa_url is not None
    assert "govqa.us" in signals.govqa_url
    assert signals.data_practices_url is not None
    assert signals.has_developer_api_link is True
    assert signals.finance_contact == "obf.internet@hennepin.us"


def test_classify_tier_open_finance():
    signals = SiteSignals(open_finance_url="https://openfinance.ramseycountymn.gov")
    assert classify_access_tier(signals) == "A"
    assert transaction_export_known(signals) == "partial"


def test_classify_tier_govqa_only():
    signals = SiteSignals(govqa_url="https://scottcountymn.govqa.us/WEBAPP/_rs/")
    assert classify_access_tier(signals) == "C"
    assert transaction_export_known(signals) == "unknown"


def test_classify_tier_opengov():
    signals = SiteSignals(opengov_url="https://anokacountymn.opengov.com/transparency")
    assert classify_access_tier(signals) == "A"
    assert transaction_export_known(signals) == "partial"


def test_is_govqa_portal():
    assert is_govqa_portal("GovQA Public Records Center. Submit Request.")
    assert not is_govqa_portal("<html>not a portal</html>")


def test_is_opengov_portal():
    assert is_opengov_portal("Powered by OpenGov transparency portal")
    assert not is_opengov_portal("<html>empty</html>")


def test_merge_preserves_manual_notes():
    existing = {
        "county_key": "test",
        "notes": "Manual note",
        "research_status": "verified_manual",
        "access_tier": "D",
    }
    surveyed = {
        "county_key": "test",
        "access_tier": "C",
        "govqa_url": "https://example.govqa.us/WEBAPP/_rs/",
        "notes": "Survey note",
        "research_status": "survey_2026-06-24",
    }
    merged = merge_survey_row(existing, surveyed, preserve_manual=True)
    assert merged["access_tier"] == "C"
    assert merged["notes"] == "Manual note"
