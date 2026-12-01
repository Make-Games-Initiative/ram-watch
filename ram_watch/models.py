from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Listing:
    source: str                     # adapter name, e.g. "ebay"
    item_id: str                    # stable id within the source
    title: str
    url: str
    price: float | None             # fixed price, or CURRENT BID for auctions (USD, whole listing)
    shipping: float | None = None   # USD for the whole listing; None = unknown
    currency: str = "USD"
    buying_options: list[str] = field(default_factory=list)  # FIXED_PRICE / AUCTION / BEST_OFFER / STORE
    end_time: datetime | None = None
    bid_count: int | None = None
    condition: str | None = None
    seller: str | None = None
    extra: str = ""                 # short structured spec text for the parser
    available: bool = True

    @property
    def key(self) -> str:
        return f"{self.source}:{self.item_id}"

    @property
    def is_auction(self) -> bool:
        return "AUCTION" in self.buying_options
