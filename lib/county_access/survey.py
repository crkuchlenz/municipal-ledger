from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlparse

import httpx

from lib.county_access.classifier import (
    build_notes,
    classify_access_tier,
    mgdpa_required,
    transaction_export_known,
)
from lib.county_access.signals import (
    SiteSignals,
    is_govqa_portal,
    is_open_finance_portal,
    is_opengov_portal,
    parse_homepage_signals,
)
from lib.county_access.slugs import slug_variants

logger = logging.getLogger(__name__)

USER_AGENT = "MunicipalLedger/1.0 (+county-access-survey)"
PROBE_TIMEOUT = httpx.Timeout(connect=2.0, read=4.0, write=4.0, pool=4.0)
DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=20.0, pool=20.0)
MAX_PROBE_SLUGS = 1


@dataclass
class CountyInput:
    county_key: str
    name: str
    website_url: str


class CountyAccessSurvey:
    def __init__(
        self,
        *,
        request_delay_seconds: float = 0.35,
        timeout_seconds: float = 15.0,
        probe_external_portals: bool = True,
        deep_probe: bool = False,
        client: httpx.Client | None = None,
    ) -> None:
        self.request_delay_seconds = request_delay_seconds
        self.probe_external_portals = probe_external_portals
        self.deep_probe = deep_probe
        self._last_request_at = 0.0
        self._owns_client = client is None
        self._http = client or httpx.Client(
            timeout=DEFAULT_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        self._probe_http = httpx.Client(
            timeout=PROBE_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            limits=httpx.Limits(max_connections=20),
        )

    def close(self) -> None:
        if self._owns_client:
            self._http.close()
            self._probe_http.close()

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.request_delay_seconds:
            time.sleep(self.request_delay_seconds - elapsed)

    def _get(self, url: str, *, probe: bool = False, retries: int = 2) -> httpx.Response | None:
        client = self._probe_http if probe else self._http
        attempts = 0 if probe else retries
        last_error: Exception | None = None
        for attempt in range(attempts + 1):
            self._throttle()
            try:
                response = client.get(url)
                self._last_request_at = time.monotonic()
                return response
            except httpx.HTTPError as exc:
                last_error = exc
                logger.debug("GET failed %s (attempt %s): %s", url, attempt + 1, exc)
                self._last_request_at = time.monotonic()
                if attempt < attempts:
                    time.sleep(0.5 * (attempt + 1))
        logger.debug("GET exhausted retries %s: %s", url, last_error)
        return None

    @staticmethod
    def _https_fallback(url: str) -> str:
        if url.startswith("http://"):
            return "https://" + url[len("http://") :]
        return url

    @staticmethod
    def _response_ok(response: httpx.Response) -> bool:
        return response.status_code < 400

    def _probe_slugs(self, county_key: str) -> list[str]:
        variants = slug_variants(county_key)
        limit = len(variants) if self.deep_probe else MAX_PROBE_SLUGS
        return variants[:limit]

    def _probe_govqa(self, county_key: str) -> str | None:
        for slug in self._probe_slugs(county_key):
            url = f"https://{slug}.govqa.us/WEBAPP/_rs/"
            response = self._get(url, probe=True)
            if response is not None and self._response_ok(response) and is_govqa_portal(response.text):
                return url
        return None

    def _probe_opengov(self, county_key: str) -> str | None:
        for slug in self._probe_slugs(county_key):
            url = f"https://{slug}.opengov.com/transparency"
            response = self._get(url, probe=True)
            if response is not None and self._response_ok(response) and is_opengov_portal(response.text):
                return url
        return None

    def _probe_open_finance(self, county_key: str, website_url: str) -> str | None:
        candidates: list[str] = []
        for slug in slug_variants(county_key)[:1]:
            candidates.append(f"https://openfinance.{slug}.gov/")

        parsed = urlparse(website_url)
        if parsed.netloc:
            host = parsed.netloc.removeprefix("www.")
            candidates.append(f"https://openfinance.{host}/")

        seen: set[str] = set()
        for url in candidates:
            if url in seen:
                continue
            seen.add(url)
            response = self._get(url, probe=True)
            if response is not None and self._response_ok(response) and is_open_finance_portal(response.text):
                return str(response.url).rstrip("/")
        return None

    def _fetch_homepage(self, website_url: str) -> httpx.Response | None:
        for url in (website_url, self._https_fallback(website_url)):
            response = self._get(url)
            if response is not None and self._response_ok(response):
                return response
        return None

    def survey_county(self, county: CountyInput) -> dict[str, str]:
        logger.info("Surveying %s (%s)", county.name, county.website_url)
        signals = SiteSignals()

        homepage = self._fetch_homepage(county.website_url)
        if homepage is not None:
            signals = parse_homepage_signals(str(homepage.url), homepage.text)
        else:
            signals.homepage_error = "HTTP error"
            logger.warning("Homepage unavailable for %s", county.county_key)

        if self.probe_external_portals:
            if not signals.govqa_url and self.deep_probe:
                signals.govqa_url = self._probe_govqa(county.county_key)
            if not signals.opengov_url:
                signals.opengov_url = self._probe_opengov(county.county_key)
            if not signals.open_finance_url and not signals.opengov_url:
                signals.open_finance_url = self._probe_open_finance(
                    county.county_key,
                    county.website_url,
                )

        tier = classify_access_tier(signals)
        surveyed_at = date.today().isoformat()

        return {
            "county_key": county.county_key,
            "name": county.name,
            "website_url": county.website_url,
            "access_tier": tier,
            "opengov_url": signals.opengov_url or "",
            "open_finance_url": signals.open_finance_url or "",
            "govqa_url": signals.govqa_url or "",
            "data_practices_url": signals.data_practices_url or "",
            "finance_contact": signals.finance_contact or "",
            "transaction_export_known": transaction_export_known(signals),
            "mgdpa_required": mgdpa_required(signals),
            "notes": build_notes(signals),
            "research_status": f"survey_{surveyed_at}",
        }

    def survey_all(self, counties: list[CountyInput]) -> Iterator[dict[str, str]]:
        for county in counties:
            yield self.survey_county(county)
