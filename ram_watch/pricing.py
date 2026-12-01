"""Price rule.

* The cap applies to the ITEM price per module, EXCLUDING shipping
  (for auctions: the CURRENT BID per module).
* Shipping only matters when unreasonable: shipping per module above
  `shipping_max_per_module` -> verdict SHIP_HIGH (alerted separately, never a match).
* Unknown shipping does not block a match; it is flagged.
* Shipping is still recorded and shown everywhere.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Listing
from .parser import FLAG_COUNT_AMBIGUOUS, MATCH, NEEDS_CHECK, Compat

V_MATCH = "match"
V_NEEDS_CHECK = "needs-check"
V_SHIP_HIGH = "ship-high"
V_OVER = "over-cap"
V_REJECT = "reject"


@dataclass
class Verdict:
    verdict: str
    price_per_module: float | None
    shipping_per_module: float | None
    notes: list[str] = field(default_factory=list)


def evaluate(listing: Listing, compat: Compat, cap: float, ship_max: float) -> Verdict:
    n = max(1, compat.module_count)
    if listing.price is None:
        return Verdict(V_REJECT if compat.status not in (MATCH, NEEDS_CHECK) else V_NEEDS_CHECK,
                       None, None, ["price unknown"])
    ppm = round(listing.price / n, 2)
    spm = round(listing.shipping / n, 2) if listing.shipping is not None else None
    notes: list[str] = []
    if spm is None:
        notes.append("shipping unknown")

    if compat.status not in (MATCH, NEEDS_CHECK):
        return Verdict(V_REJECT, ppm, spm, notes)
    if ppm > cap:
        return Verdict(V_OVER, ppm, spm, notes)

    status = compat.status
    if status == MATCH and FLAG_COUNT_AMBIGUOUS in compat.flags and listing.price > cap:
        # only cheap enough if "x4"/"x8" really is a module count, not the chip width
        notes.append(f"under cap only if 'x{n}' means {n} modules")
        status = NEEDS_CHECK
    if status == NEEDS_CHECK:
        return Verdict(V_NEEDS_CHECK, ppm, spm, notes)
    if spm is not None and spm > ship_max:
        notes.append(f"shipping ${spm:.2f}/module > ${ship_max:.2f}")
        return Verdict(V_SHIP_HIGH, ppm, spm, notes)
    return Verdict(V_MATCH, ppm, spm, notes)
