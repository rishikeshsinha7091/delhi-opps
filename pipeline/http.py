"""A deliberately polite HTTP fetcher.

- Checks robots.txt for every URL before fetching it (cached per host).
- Waits at least HTTP_MIN_INTERVAL_S between requests to the same host.
- Identifies itself honestly with a bot User-Agent.
- Treats 401/403/429 and challenge pages as "blocked": the caller skips the
  source instead of trying to get around it.
"""
from __future__ import annotations

import time
import urllib.robotparser
from urllib.parse import urlsplit

import httpx

from . import config


class BlockedError(Exception):
    """The site disallows us (robots.txt, 403/429, captcha). Skip, don't retry."""


_CHALLENGE_MARKERS = ("captcha", "cf-challenge", "challenge-platform", "are you a robot", "access denied")


class PoliteFetcher:
    def __init__(self, client: httpx.Client | None = None, min_interval: float | None = None,
                 sleep=time.sleep, clock=time.monotonic):
        self.client = client or httpx.Client(
            headers={"User-Agent": config.USER_AGENT, "Accept-Language": "en-IN,en;q=0.8"},
            timeout=config.HTTP_TIMEOUT_S,
            follow_redirects=True,
        )
        self.min_interval = config.HTTP_MIN_INTERVAL_S if min_interval is None else min_interval
        self._sleep = sleep
        self._clock = clock
        self._last_hit: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.requests_made = 0

    # ----- robots -----
    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        rp = urllib.robotparser.RobotFileParser()
        try:
            resp = self._get(f"{origin}/robots.txt")
        except httpx.HTTPError as exc:
            # Can't read robots.txt: be conservative and treat the site as off-limits.
            raise BlockedError(f"robots.txt unreachable for {origin}: {exc}") from exc
        if resp.status_code in (401, 403):
            rp.disallow_all = True
        elif resp.status_code >= 400:
            rp.allow_all = True  # no robots.txt (404 etc.) means no restrictions
        else:
            rp.parse(resp.text.splitlines())
        self._robots[origin] = rp
        return rp

    def allowed(self, url: str) -> bool:
        return self._robots_for(url).can_fetch(config.USER_AGENT, url)

    # ----- fetching -----
    def _throttle(self, host: str) -> None:
        last = self._last_hit.get(host)
        if last is not None:
            wait = self.min_interval - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_hit[host] = self._clock()

    def _get(self, url: str) -> httpx.Response:
        self._throttle(urlsplit(url).netloc)
        self.requests_made += 1
        return self.client.get(url)

    def get_text(self, url: str) -> str:
        if not self.allowed(url):
            raise BlockedError(f"robots.txt disallows {url}")
        resp = self._get(url)
        if resp.status_code in (401, 403, 429):
            raise BlockedError(f"HTTP {resp.status_code} from {url}")
        resp.raise_for_status()
        text = resp.text
        head = text[:4000].lower()
        if any(m in head for m in _CHALLENGE_MARKERS) and len(text) < 20000:
            raise BlockedError(f"challenge/captcha page at {url}")
        return text

    def close(self) -> None:
        self.client.close()
