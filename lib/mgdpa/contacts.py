from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
SKIP_EMAIL_DOMAINS = {
    "example.com",
    "sentry.io",
    "wixpress.com",
    "google.com",
    "facebook.com",
    "twitter.com",
    "instagram.com",
    "youtube.com",
    "linkedin.com",
    "gmail.com",
    "yahoo.com",
    "hotmail.com",
}
EMAIL_PRIORITY = (
    "data.practices",
    "datapractices",
    "data_practices",
    "coadmin",
    "county.admin",
    "administrator",
    "auditor",
    "finance",
    "treasurer",
    "admin",
    "records",
    "clerk",
)


@dataclass(frozen=True)
class ResolvedContact:
    email: str | None
    source: str
    delivery_channel: str
    notes: str = ""


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _email_score(email: str) -> tuple[int, str]:
    lowered = email.lower()
    for index, token in enumerate(EMAIL_PRIORITY):
        if token in lowered:
            return index, lowered
    return len(EMAIL_PRIORITY), lowered


def _is_plausible_email(email: str) -> bool:
    lowered = _normalize_email(email)
    if "@" not in lowered:
        return False
    domain = lowered.split("@", 1)[1]
    if domain in SKIP_EMAIL_DOMAINS:
        return False
    if lowered.endswith(".png") or lowered.endswith(".jpg"):
        return False
    return True


def extract_emails_from_html(html: str) -> set[str]:
    soup = BeautifulSoup(html, "lxml")
    emails: set[str] = set()

    for anchor in soup.select("a[href^=mailto]"):
        href = anchor["href"].split(":", 1)[1].split("?")[0]
        if _is_plausible_email(href):
            emails.add(_normalize_email(href))

    for match in EMAIL_RE.findall(soup.get_text(" ")):
        if _is_plausible_email(match):
            emails.add(_normalize_email(match))

    return emails


def pick_best_email(emails: set[str]) -> str | None:
    if not emails:
        return None
    return sorted(emails, key=_email_score)[0]


def _candidate_urls(county: dict[str, str]) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if county.get("finance_contact"):
        urls.append(("matrix_finance_contact", county["finance_contact"]))

    for field, source in (
        ("data_practices_url", "data_practices_page"),
        ("website_url", "homepage"),
    ):
        value = county.get(field, "")
        if value:
            urls.append((source, value))

    website = county.get("website_url", "")
    if website:
        parsed = urlparse(website)
        base = f"{parsed.scheme}://{parsed.netloc}"
        for path in (
            "/government/county_administrator",
            "/departments/administrator",
            "/departments/county-administrator",
            "/departments/auditor",
            "/departments/auditor-treasurer",
            "/departments/admin",
            "/your-government/data-practices",
            "/government/data-practices",
        ):
            urls.append(("admin_page_probe", urljoin(base, path)))

    return urls


class ContactResolver:
    def __init__(
        self,
        *,
        request_delay_seconds: float = 0.35,
        scrape: bool = True,
    ) -> None:
        self.scrape = scrape
        self.request_delay_seconds = request_delay_seconds
        self._http = httpx.Client(
            timeout=httpx.Timeout(connect=5.0, read=15.0, write=15.0, pool=15.0),
            follow_redirects=True,
            headers={"User-Agent": "MunicipalLedger/1.0 (+mgdpa-batch)"},
        )

    def close(self) -> None:
        self._http.close()

    def _fetch_emails(self, url: str) -> set[str]:
        self._throttle()
        try:
            response = self._http.get(url)
        except httpx.HTTPError as exc:
            logger.debug("Contact fetch failed %s: %s", url, exc)
            return set()

        if response.status_code >= 400:
            return set()
        return extract_emails_from_html(response.text)

    def _throttle(self) -> None:
        if self.request_delay_seconds > 0:
            time.sleep(self.request_delay_seconds)

    def resolve(self, county: dict[str, str]) -> ResolvedContact:
        if county.get("govqa_url"):
            channel = "govqa_or_email"
            notes = f"GovQA portal available: {county['govqa_url']}"
        else:
            channel = "email"
            notes = ""

        if county.get("finance_contact"):
            return ResolvedContact(
                email=_normalize_email(county["finance_contact"]),
                source="matrix_finance_contact",
                delivery_channel=channel,
                notes=notes,
            )

        if not self.scrape:
            return ResolvedContact(
                email=None,
                source="unresolved",
                delivery_channel=channel,
                notes=notes or "No finance contact in matrix; run with contact scrape enabled",
            )

        discovered: dict[str, str] = {}
        for source, value in _candidate_urls(county):
            if source == "matrix_finance_contact":
                continue
            emails = self._fetch_emails(value)
            for email in emails:
                discovered.setdefault(email, source)

        best = pick_best_email(set(discovered))
        if best:
            return ResolvedContact(
                email=best,
                source=discovered[best],
                delivery_channel=channel,
                notes=notes,
            )

        unresolved_note = "No recipient email found; lookup Responsible Authority in data practices policy"
        if county.get("data_practices_url"):
            unresolved_note += f" ({county['data_practices_url']})"
        if notes:
            unresolved_note = f"{notes}. {unresolved_note}"

        return ResolvedContact(
            email=None,
            source="unresolved",
            delivery_channel=channel,
            notes=unresolved_note,
        )
