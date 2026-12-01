"""pcserverandparts.com (BigCommerce).

robots.txt (2026-10-27) disallows /search.php and faceted-filter URLs
(`?_bc_fsnf=1`), but allows plain category pages, so we page through
/components/ram-memory/ddr4/?page=N.  Each product card carries
data-name / data-product-price attributes plus spec chips, which we use as
the parser's `extra` text.  Shipping is not shown on category pages -> None.
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from ..models import Listing
from .base import Adapter

BASE = "https://pcserverandparts.com/components/ram-memory/ddr4/"


class PcServerAndParts(Adapter):
    name = "pcserverandparts"
    stop_when_empty = True

    def pages(self) -> list[str]:
        n = int(self.conf.get("max_pages", 8))
        return [BASE] + [f"{BASE}?page={i}" for i in range(2, n + 1)]

    def parse(self, content: str, url: str) -> list[Listing]:
        soup = BeautifulSoup(content, "html.parser")
        out = []
        for art in soup.select("article[data-entity-id]"):
            name = (art.get("data-name") or "").strip()
            pid = art.get("data-entity-id")
            if not name or not pid:
                continue
            try:
                price = float(art.get("data-product-price") or "nan")
            except ValueError:
                price = None
            if price != price:  # NaN
                price = None
            a = art.select_one("h3.card-title a") or art.select_one("a[href]")
            href = a.get("href") if a else url
            chips = [li.get_text(" ", strip=True) for li in art.select(".pcsp-snippet__spec")]
            eyebrow = [s.get_text(" ", strip=True) for s in art.select(".pcsp-snippet__eyebrow span")]
            extra = " ".join(chips + eyebrow)
            out.append(Listing(source=self.name, item_id=str(pid), title=name, url=href,
                               price=price, shipping=self.conf.get("assume_shipping"),
                               buying_options=["STORE"], extra=extra,
                               condition=None, seller="pcserverandparts.com"))
        return out
