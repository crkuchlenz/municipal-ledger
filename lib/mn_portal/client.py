from __future__ import annotations

import time

import httpx

DEFAULT_BASE_URL = "https://mn.gov/portal/government/local"
DEFAULT_COUNTIES_PATH = "/counties"
USER_AGENT = "MunicipalLedger/1.0 (+https://mn.gov/portal/government/local/counties)"


class MnPortalClient:
    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        counties_path: str = DEFAULT_COUNTIES_PATH,
        request_delay_seconds: float = 1.0,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.counties_path = counties_path
        self.request_delay_seconds = request_delay_seconds
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._last_request_at = 0.0
        self._http = httpx.Client(
            timeout=self.timeout_seconds,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.request_delay_seconds:
            time.sleep(self.request_delay_seconds - elapsed)

    def close(self) -> None:
        self._http.close()

    def fetch(self, path: str) -> str:
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            self._throttle()
            try:
                response = self._http.get(url)
                response.raise_for_status()
                self._last_request_at = time.monotonic()
                return response.text
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(attempt * self.request_delay_seconds)

        assert last_error is not None
        raise last_error

    def fetch_counties_page(self) -> str:
        return self.fetch(self.counties_path)
