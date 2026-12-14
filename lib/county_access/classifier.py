from __future__ import annotations

from lib.county_access.signals import SiteSignals

ACCESS_TIERS = ("A", "B", "C", "D", "E", "F")


def classify_access_tier(signals: SiteSignals) -> str:
    if signals.opengov_url or signals.open_finance_url:
        return "A"
    if signals.transparency_url and not signals.opengov_url:
        return "B"
    if signals.govqa_url:
        return "C"
    if signals.data_practices_url:
        return "D"
    if signals.has_check_register_link:
        return "E"
    return "F"


def transaction_export_known(signals: SiteSignals) -> str:
    if signals.opengov_url or signals.open_finance_url:
        return "partial"
    if signals.has_check_register_link:
        return "partial"
    if signals.has_developer_api_link:
        return "no"
    return "unknown"


def mgdpa_required(signals: SiteSignals) -> str:
    if signals.opengov_url or signals.open_finance_url:
        return "maybe"
    return "yes"


def build_notes(signals: SiteSignals) -> str:
    parts: list[str] = []
    if signals.open_finance_url:
        parts.append(f"Open Finance: {signals.open_finance_url}")
    if signals.opengov_url:
        parts.append(f"OpenGov: {signals.opengov_url}")
    if signals.govqa_url:
        parts.append(f"GovQA: {signals.govqa_url}")
    if signals.data_practices_url:
        parts.append(f"Data practices: {signals.data_practices_url}")
    if signals.has_check_register_link:
        parts.append("Homepage links mention check register/warrants")
    if signals.has_acfr_link:
        parts.append("ACFR/audit reports linked (aggregate)")
    if signals.has_developer_api_link:
        parts.append("Developer/API portal linked (verify scope)")
    if signals.homepage_error:
        parts.append(f"Homepage fetch failed: {signals.homepage_error}")
    if not parts:
        parts.append("No financial access signals detected on homepage; MGDPA request likely required")
    return "; ".join(parts)
