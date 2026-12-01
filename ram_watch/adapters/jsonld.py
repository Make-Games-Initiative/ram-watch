"""Generic watch-list adapter: fetch specific product pages and read their
schema.org Product JSON-LD (name, mpn, offers.price, availability).

Reads only the product pages the user lists in `[sources.jsonld].urls` in
config.toml; it does not crawl or search a site.  Works with any store that
publishes schema.org Product markup on its product pages.
"""
from __future__ import annotations

import json
import re

from ..models import Listing
from .base import Adapter

_RX_LD = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


class JsonLdProducts(Adapter):
    name = "jsonld"

    def pages(self) -> list[str]:
        return list(self.conf.get("urls", []))

    def fetch_fixture(self, fixtures_dir):
        name = self.fixture_name()
        if not name or not (fixtures_dir / name).is_file():
            return []
        url = self.pages()[0] if self.pages() else "https://example.invalid/fixture"
        return self.parse((fixtures_dir / name).read_text(encoding="utf-8"), url)

    def parse(self, content: str, url: str) -> list[Listing]:
        out = []
        for m in _RX_LD.finditer(content):
            try:
                data = json.loads(m.group(1))
            except json.JSONDecodeError:
                continue
            for node in _walk(data):
                if node.get("@type") != "Product":
                    continue
                offers = node.get("offers") or {}
                if isinstance(offers, list):
                    offers = offers[0] if offers else {}
                try:
                    price = float(offers.get("price") or offers.get("lowPrice"))
                except (TypeError, ValueError):
                    price = None
                if offers.get("priceCurrency", "USD") != "USD":
                    continue
                mpn = node.get("mpn") or node.get("sku") or ""
                title = f"{mpn} {node.get('name', '')}".strip()
                avail = "InStock" in str(offers.get("availability", "InStock"))
                out.append(Listing(source=self.name, item_id=offers.get("url") or url, title=title,
                                   url=offers.get("url") or url, price=price,
                                   shipping=self.conf.get("assume_shipping"),
                                   buying_options=["STORE"], available=avail,
                                   condition=str(offers.get("itemCondition", "")).rsplit("/", 1)[-1] or None))
        return out
