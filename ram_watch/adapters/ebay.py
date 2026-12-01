"""eBay via the official Buy > Browse API (application token, client-credentials).

Search only -- no bidding, no scraping of ebay.com pages.  Keys come from env
(EBAY_CLIENT_ID / EBAY_CLIENT_SECRET, or a .env file next to config.toml).
"""
from __future__ import annotations

import base64
import logging
import os
import time
from datetime import datetime
from urllib.parse import quote

import requests

from .. import USER_AGENT
from ..models import Listing
from .base import Adapter

log = logging.getLogger(__name__)

HOSTS = {"production": "https://api.ebay.com", "sandbox": "https://api.sandbox.ebay.com"}
SCOPE = "https://api.ebay.com/oauth/api_scope"


def _iso(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _money(d) -> float | None:
    try:
        return float(d["value"]) if d else None
    except (KeyError, TypeError, ValueError):
        return None


def summary_to_listing(it: dict, source: str = "ebay") -> Listing:
    opts = it.get("buyingOptions") or []
    bid = _money(it.get("currentBidPrice"))
    price = bid if ("AUCTION" in opts and bid is not None) else _money(it.get("price"))
    if price is None:
        price = bid
    ship = None
    for so in it.get("shippingOptions") or []:
        c = _money(so.get("shippingCost"))
        if c is not None:
            ship = c if ship is None else min(ship, c)
        elif so.get("shippingCostType") == "FREE":
            ship = 0.0
    return Listing(
        source=source, item_id=it["itemId"], title=it.get("title", ""),
        url=it.get("itemWebUrl") or it.get("itemAffiliateWebUrl") or "",
        price=price, shipping=ship,
        currency=(it.get("currentBidPrice") or it.get("price") or {}).get("currency", "USD"),
        buying_options=opts, end_time=_iso(it.get("itemEndDate")),
        bid_count=it.get("bidCount"), condition=it.get("condition"),
        seller=(it.get("seller") or {}).get("username"),
    )


class EbayBrowse(Adapter):
    name = "ebay"
    needs_keys = True

    def __init__(self, conf: dict):
        super().__init__(conf)
        self.env = os.environ.get("EBAY_ENV", conf.get("environment", "production"))
        self.host = HOSTS[self.env]
        self.client_id = os.environ.get("EBAY_CLIENT_ID")
        self.client_secret = os.environ.get("EBAY_CLIENT_SECRET")
        self._token: str | None = None
        self._token_exp = 0.0
        self.s = requests.Session()
        self.s.headers["User-Agent"] = USER_AGENT

    @property
    def has_keys(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def token(self) -> str:
        if self._token and time.time() < self._token_exp - 120:
            return self._token
        basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        r = self.s.post(f"{self.host}/identity/v1/oauth2/token",
                        headers={"Authorization": f"Basic {basic}",
                                 "Content-Type": "application/x-www-form-urlencoded"},
                        data={"grant_type": "client_credentials", "scope": SCOPE}, timeout=30)
        r.raise_for_status()
        j = r.json()
        self._token, self._token_exp = j["access_token"], time.time() + int(j.get("expires_in", 7200))
        return self._token

    def _headers(self) -> dict:
        h = {"Authorization": f"Bearer {self.token()}",
             "X-EBAY-C-MARKETPLACE-ID": self.conf.get("marketplace", "EBAY_US")}
        zip_ = self.conf.get("ship_to_zip")
        if zip_:
            h["X-EBAY-C-ENDUSERCTX"] = f"contextualLocation=country%3DUS%2Czip%3D{zip_}"
        return h

    def pages(self) -> list[str]:
        qs = self.conf.get("queries", [])
        flt = "buyingOptions:{FIXED_PRICE|AUCTION|BEST_OFFER},deliveryCountry:US"
        extra = self.conf.get("extra_filter")
        if extra:
            flt += "," + extra
        cat = self.conf.get("category_ids")
        urls = []
        for q in qs:
            u = (f"{self.host}/buy/browse/v1/item_summary/search?q={quote(q)}"
                 f"&filter={quote(flt, safe=':{}|,')}&limit={int(self.conf.get('limit', 100))}")
            if cat:
                u += f"&category_ids={cat}"
            urls.append(u)
        return urls

    def parse(self, content, url):  # content is a dict (JSON) here
        import json
        data = json.loads(content) if isinstance(content, str) else content
        return [summary_to_listing(it, self.name) for it in data.get("itemSummaries", [])]

    def fetch(self, client=None) -> list[Listing]:
        out, seen = [], set()
        for url in self.pages():
            r = self.s.get(url, headers=self._headers(), timeout=30)
            if r.status_code == 429:
                log.warning("[ebay] rate limited; stopping this cycle")
                break
            r.raise_for_status()
            for x in self.parse(r.text, url):
                if x.key not in seen:
                    seen.add(x.key)
                    out.append(x)
            time.sleep(1.0)
        return out

    def get_item(self, item_id: str) -> Listing | None | str:
        """Re-check one item (auction near end).  Returns Listing, or 'ended' if gone."""
        r = self.s.get(f"{self.host}/buy/browse/v1/item/{quote(item_id, safe='')}",
                       headers=self._headers(), timeout=30)
        if r.status_code in (404, 410):
            return "ended"
        r.raise_for_status()
        return summary_to_listing(r.json(), self.name)
