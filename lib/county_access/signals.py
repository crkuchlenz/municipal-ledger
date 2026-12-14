from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

LINK_PATTERNS: dict[str, re.Pattern[str]] = {
    "govqa": re.compile(r"govqa\.us", re.I),
    "opengov": re.compile(r"opengov\.com", re.I),
    "open_finance": re.compile(r"openfinance\.", re.I),
    "data_practices": re.compile(
        r"data[-_ ]practices|mgdpa|chapter[- ]13|public[- ]records|information[- ]policy",
        re.I,
    ),
    "transparency": re.compile(r"transparency|open[- ]finance|budget[- ]explorer|checkbook", re.I),
    "check_register": re.compile(
        r"check[- ]register|warrant|claims[- ]docket|vendor[- ]payment|accounts[- ]payable",
        re.I,
    ),
    "finance": re.compile(r"/finance|/budget|/auditor|financial[- ]report", re.I),
    "acfr": re.compile(r"annual[- ]comprehensive|acfr|audited[- ]financial", re.I),
    "developer_api": re.compile(r"developer[- ]portal|/api/|apideveloper", re.I),
}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


@dataclass
class SiteSignals:
    homepage_ok: bool = False
    homepage_error: str | None = None
    govqa_url: str | None = None
    opengov_url: str | None = None
    open_finance_url: str | None = None
    data_practices_url: str | None = None
    transparency_url: str | None = None
    finance_contact: str | None = None
    has_check_register_link: bool = False
    has_acfr_link: bool = False
    has_developer_api_link: bool = False
    matched_links: list[str] = field(default_factory=list)


def _normalize_href(base_url: str, href: str) -> str | None:
    if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
        return None
    return urljoin(base_url, href)


def _score_data_practices(url: str, text: str) -> int:
    combined = f"{url} {text}".lower()
    score = 0
    if "data-practices" in combined or "data_practices" in combined:
        score += 3
    if "policy" in combined and "public" in combined:
        score += 2
    if "request" in combined:
        score += 1
    if url.lower().endswith(".pdf"):
        score += 1
    return score


def parse_homepage_signals(base_url: str, html: str) -> SiteSignals:
    signals = SiteSignals(homepage_ok=True)
    soup = BeautifulSoup(html, "lxml")
    best_dp: tuple[int, str] | None = None

    for anchor in soup.find_all("a", href=True):
        href = _normalize_href(base_url, anchor.get("href", ""))
        if not href:
            continue
        text = anchor.get_text(" ", strip=True)
        link_blob = f"{href} {text}"

        if LINK_PATTERNS["govqa"].search(href):
            signals.govqa_url = signals.govqa_url or href.split("?")[0].rstrip("/") + "/"
            if not signals.govqa_url.endswith("/WEBAPP/_rs/"):
                parsed = urlparse(href)
                signals.govqa_url = f"{parsed.scheme}://{parsed.netloc}/WEBAPP/_rs/"

        if LINK_PATTERNS["opengov"].search(href):
            parsed = urlparse(href)
            signals.opengov_url = signals.opengov_url or (
                f"{parsed.scheme}://{parsed.netloc}/transparency"
            )

        if LINK_PATTERNS["open_finance"].search(href):
            signals.open_finance_url = signals.open_finance_url or href.rstrip("/")

        if LINK_PATTERNS["transparency"].search(link_blob):
            signals.transparency_url = signals.transparency_url or href

        if LINK_PATTERNS["check_register"].search(link_blob):
            signals.has_check_register_link = True

        if LINK_PATTERNS["acfr"].search(link_blob):
            signals.has_acfr_link = True

        if LINK_PATTERNS["developer_api"].search(link_blob):
            signals.has_developer_api_link = True

        if LINK_PATTERNS["data_practices"].search(link_blob):
            score = _score_data_practices(href, text)
            if best_dp is None or score > best_dp[0]:
                best_dp = (score, href)

        if any(pat.search(link_blob) for pat in LINK_PATTERNS.values()):
            signals.matched_links.append(href)

    if best_dp:
        signals.data_practices_url = best_dp[1]

    page_text = soup.get_text(" ", strip=True)
    emails = EMAIL_RE.findall(page_text)
    finance_emails = [
        e
        for e in emails
        if any(k in e.lower() for k in ("finance", "auditor", "budget", "admin", "clerk", "obf"))
    ]
    if finance_emails:
        signals.finance_contact = finance_emails[0]

    return signals


def is_govqa_portal(html: str) -> bool:
    lowered = html.lower()
    return "govqa" in lowered and any(
        token in lowered for token in ("submit request", "records center", "data request")
    )


def is_opengov_portal(html: str) -> bool:
    lowered = html.lower()
    return "opengov" in lowered and any(
        token in lowered for token in ("transparency", "powered by opengov", "budget")
    )


def is_open_finance_portal(html: str) -> bool:
    lowered = html.lower()
    return "open finance" in lowered or (
        "open" in lowered and "expenditure" in lowered and "finance" in lowered
    )
