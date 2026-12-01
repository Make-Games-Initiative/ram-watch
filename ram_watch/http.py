"""Polite HTTP: honest User-Agent, robots.txt (wildcard-aware via protego),
per-host minimum delay, and bot-challenge detection.  There is deliberately
NO retry-around-challenge, cookie replay, proxy or header spoofing: if a site
answers with a CAPTCHA/JS challenge the adapter is skipped."""
from __future__ import annotations

import logging
import time
from urllib.parse import urlsplit

import requests
from protego import Protego

from . import USER_AGENT

log = logging.getLogger(__name__)
UA_TOKEN = "ram-watch"


class Blocked(Exception):
    """robots.txt disallows the URL, or the site served a bot challenge."""


class PoliteClient:
    def __init__(self, contact: str | None = None, min_delay_s: float = 5.0, timeout: float = 30.0):
        ua = USER_AGENT if not contact else f"{USER_AGENT[:-1]}; contact {contact})"
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": ua, "Accept-Language": "en-US,en;q=0.8"})
        self.min_delay_s = min_delay_s
        self.timeout = timeout
        self._robots: dict[str, Protego | None] = {}
        self._last: dict[str, float] = {}

    # ---------------------------------------------------------------- robots
    def _robots_for(self, url: str) -> Protego | None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            try:
                r = self.s.get(origin + "/robots.txt", timeout=self.timeout)
                if r.status_code == 200 and not _is_challenge(r):
                    self._robots[origin] = Protego.parse(r.text)
                elif 400 <= r.status_code < 500 and r.status_code not in (401, 403, 429):
                    self._robots[origin] = Protego.parse("")      # no robots.txt => allowed
                else:
                    self._robots[origin] = None                   # unknown => be conservative
            except requests.RequestException as e:
                log.warning("robots.txt fetch failed for %s: %s", origin, e)
                self._robots[origin] = None
        return self._robots[origin]

    def allowed(self, url: str) -> bool:
        rp = self._robots_for(url)
        return bool(rp and rp.can_fetch(url, UA_TOKEN))

    def _wait(self, url: str) -> None:
        host = urlsplit(url).netloc
        rp = self._robots.get(f"{urlsplit(url).scheme}://{host}")
        delay = self.min_delay_s
        if rp is not None:
            cd = rp.crawl_delay(UA_TOKEN)
            if cd:
                delay = max(delay, float(cd))
        last = self._last.get(host)
        if last is not None:
            gap = time.monotonic() - last
            if gap < delay:
                time.sleep(delay - gap)
        self._last[host] = time.monotonic()

    def get(self, url: str, **kw) -> requests.Response:
        if not self.allowed(url):
            raise Blocked(f"robots.txt disallows {url}")
        self._wait(url)
        r = self.s.get(url, timeout=self.timeout, **kw)
        if _is_challenge(r):
            raise Blocked(f"bot challenge at {url} (HTTP {r.status_code}); not bypassing")
        r.raise_for_status()
        return r


def _is_challenge(r: requests.Response) -> bool:
    if r.status_code in (403, 429, 503) and ("cf-ray" in r.headers or "cloudflare" in r.headers.get("server", "").lower()):
        return True
    head = r.text[:3000].lower() if r.headers.get("content-type", "").startswith("text/html") else ""
    return any(s in head for s in ("<title>attention required! | cloudflare",
                                   "<title>just a moment", "cf-chl-", "px-captcha",
                                   "<title>access denied", "<title>robot check"))
