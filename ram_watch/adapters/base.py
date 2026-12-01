from __future__ import annotations

import logging
from pathlib import Path

from ..http import PoliteClient
from ..models import Listing

log = logging.getLogger(__name__)


class Adapter:
    """One adapter per site.  Subclasses implement `pages()` and `parse()`.

    `fetch()` goes over the network through PoliteClient (robots + delays);
    `fetch_fixture()` parses a saved page instead (dry-run / tests).
    """
    name = "base"
    needs_keys = False

    def __init__(self, conf: dict):
        self.conf = conf
        self.enabled = bool(conf.get("enabled", True))

    def pages(self) -> list[str]:
        raise NotImplementedError

    def parse(self, content: str, url: str) -> list[Listing]:
        raise NotImplementedError

    def fetch(self, client: PoliteClient) -> list[Listing]:
        out: list[Listing] = []
        seen: set[str] = set()
        for url in self.pages():
            r = client.get(url)
            got = [x for x in self.parse(r.text, url) if x.key not in seen]
            if not got and self.stop_when_empty:
                break
            for x in got:
                seen.add(x.key)
            out.extend(got)
        return out

    stop_when_empty = False

    def fixture_name(self) -> str | None:
        return self.conf.get("fixture")

    def fetch_fixture(self, fixtures_dir: Path) -> list[Listing]:
        name = self.fixture_name()
        if not name:
            return []
        p = fixtures_dir / name
        if not p.is_file():
            log.warning("[%s] fixture %s missing", self.name, p)
            return []
        return self.parse(p.read_text(encoding="utf-8"), self.pages()[0] if self.pages() else "")
