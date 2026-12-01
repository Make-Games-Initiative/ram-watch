"""A-Tech Memory (atechmemory.com, Shopify).

Uses the storefront's public predictive-search JSON (/search/suggest.json),
which robots.txt (2026-10-27) does not disallow.  A-Tech sells NEW
third-party "equivalent" modules; the parser flags those as such.
Shipping is not in the JSON -> None (or `assume_shipping` from config).
"""
from __future__ import annotations

import json
from urllib.parse import quote, urlsplit

from ..models import Listing
from .base import Adapter

BASE = "https://atechmemory.com"


class ATech(Adapter):
    name = "atech"

    def pages(self) -> list[str]:
        qs = self.conf.get("queries", ["64GB LRDIMM 2666", "64GB LRDIMM 2933", "64GB LRDIMM 3200"])
        lim = int(self.conf.get("limit", 10))
        return [f"{BASE}/search/suggest.json?q={quote(q)}&resources%5Btype%5D=product"
                f"&resources%5Blimit%5D={lim}" for q in qs]

    def parse(self, content: str, url: str) -> list[Listing]:
        data = json.loads(content)
        prods = data.get("resources", {}).get("results", {}).get("products", [])
        out = []
        for p in prods:
            try:
                price = float(p.get("price"))
            except (TypeError, ValueError):
                price = None
            path = urlsplit(p.get("url", "")).path or f"/products/{p.get('handle')}"
            out.append(Listing(source=self.name, item_id=str(p.get("id") or p.get("handle")),
                               title=(p.get("title") or "").strip(), url=BASE + path, price=price,
                               shipping=self.conf.get("assume_shipping"), buying_options=["STORE"],
                               condition="New (third-party)", seller="atechmemory.com",
                               available=bool(p.get("available", True))))
        return out
