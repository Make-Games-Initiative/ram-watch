"""Known DDR4 LRDIMM part-number families.

Each family regex captures the speed code so 2933/3200 bins of the same die
are recognised too.  `verified` records whether the exact part number was
confirmed by a web search on 2026-10-27 (see README "Part numbers").
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PartInfo:
    part: str
    vendor: str
    capacity_gb: int
    kind: str          # "LRDIMM" | "RDIMM" | "LRDIMM-3DS"
    rank: str | None   # e.g. "4DRx4"
    speed: int | None
    verified: bool


# speed-code maps per vendor
_MICRON_SPEED = {"2G3": 2400, "2G6": 2666, "2G9": 2933, "3G2": 3200}
_SAMSUNG_SPEED = {"CRC": 2400, "CTD": 2666, "CVF": 2933, "CWE": 3200}
_HYNIX_SPEED = {"UH": 2400, "VK": 2666, "WM": 2933, "XN": 3200}

# Known part numbers, and whether a search confirmed them.
VERIFIED_PARTS = {
    "MTA72ASS8G72LZ-2G6": True,    # Micron datasheet + listings (4DRx4 2666 LRDIMM)
    "M386A8K40BM2-CTD": True,      # Samsung, many listings (4DRx4 2666 LRDIMM)
    "M386A8K40CM2-CTD": True,      # Samsung, many listings (4Rx4 2666 LRDIMM)
    "HMAA8GL7AMR4N-VK": True,      # SK hynix, listings (4DRx4 2666 LRDIMM)
    "HMAA8GL7CPR4N-VK": True,      # SK hynix, listings (4Rx4 2666 LRDIMM)
    "CT64G4LFQ4266": True,         # Crucial, Puget/SHI/CDW (quad-rank 2666 LRDIMM)
    "CT64G4LFQ426A": False,        # NOT found by search -- probably a typo of CT64G4LFQ4266
}

_FAMILIES: list[tuple[re.Pattern, str, int, str, str | None, dict | None]] = [
    # Micron 64GB quad-rank LRDIMM: MTA72ASS8G72LZ-2G6J2, -2G6B2QG, -2G9..., -3G2...
    (re.compile(r"\bMTA72ASS8G72LZ-?(\d[A-Z]\d)"), "Micron", 64, "LRDIMM", "4DRx4", _MICRON_SPEED),
    # Samsung 64GB 4DRx4 LRDIMM: M386A8K40BM2-CTD, M386A8K40CM2-CVF ...
    (re.compile(r"\bM386A8K40[A-Z]M\d-?([A-Z]{3})"), "Samsung", 64, "LRDIMM", "4DRx4", _SAMSUNG_SPEED),
    # Samsung 32GB 2Rx4 LRDIMM (reject on capacity)
    (re.compile(r"\bM386A4K40[A-Z]B\d-?([A-Z]{3})"), "Samsung", 32, "LRDIMM", "2Rx4", _SAMSUNG_SPEED),
    # Samsung 128GB 3DS LRDIMM (reject)
    (re.compile(r"\bM386AAG40[A-Z]M\d-?([A-Z]{3})"), "Samsung", 128, "LRDIMM-3DS", "8DRx4", _SAMSUNG_SPEED),
    # Samsung RDIMM family M393 (reject)
    (re.compile(r"\bM393A\w{4,8}-?([A-Z]{3})"), "Samsung", 0, "RDIMM", None, _SAMSUNG_SPEED),
    # SK hynix 64GB 4DRx4 LRDIMM: HMAA8GL7AMR4N-VK, HMAA8GL7CPR4N-WM ...
    (re.compile(r"\bHMAA8GL7[A-Z]{2}R4N-?([A-Z]{2})"), "SK hynix", 64, "LRDIMM", "4DRx4", _HYNIX_SPEED),
    # SK hynix 32GB 2Rx4 LRDIMM
    (re.compile(r"\bHMA84GL7[A-Z]{2}R4N-?([A-Z]{2})"), "SK hynix", 32, "LRDIMM", "2Rx4", _HYNIX_SPEED),
    # SK hynix 128GB 3DS LRDIMM
    (re.compile(r"\bHMABAGL7[A-Z]{2}R4N-?([A-Z]{2})"), "SK hynix", 128, "LRDIMM-3DS", "8DRx4", _HYNIX_SPEED),
    # SK hynix RDIMM HMA*GR7 (reject)
    (re.compile(r"\bHMA[A-Z0-9]{2,3}GR7[A-Z]{2,3}R\dN-?([A-Z]{2})"), "SK hynix", 0, "RDIMM", None, _HYNIX_SPEED),
    # Crucial 64GB LRDIMM: CT64G4LFQ4266 / CT64G4LFQ4293 / CT64G4LFQ424A (2400!) / CT64G4LFQ426A
    (re.compile(r"\bCT64G4LFQ4(2\d)(\w)?"), "Crucial", 64, "LRDIMM", "4Rx4", None),
]

_CRUCIAL_SPEED = {"24": 2400, "26": 2666, "29": 2933, "32": 3200}


def lookup(text: str) -> PartInfo | None:
    """Return the first known part family found in (upper-cased) text."""
    t = text.upper()
    for rx, vendor, cap, kind, rank, speeds in _FAMILIES:
        m = rx.search(t)
        if not m:
            continue
        part = m.group(0)
        if vendor == "Crucial":
            speed = _CRUCIAL_SPEED.get(m.group(1))
        else:
            speed = (speeds or {}).get(m.group(1))
        verified = any(part.replace("-", "").startswith(k.replace("-", "")) and VERIFIED_PARTS[k]
                       for k in VERIFIED_PARTS)
        return PartInfo(part=part, vendor=vendor, capacity_gb=cap, kind=kind,
                        rank=rank, speed=speed, verified=verified)
    return None
