"""Title parser: decides whether a listing is a compatible DDR4 64GB LRDIMM.

Target: DDR4 LRDIMM, 64GB per module, ECC, >= 2666 MT/s.  4DRx4 preferred,
2DRx4 acceptable but flagged.  Anything ambiguous between RDIMM and LRDIMM is
NEEDS-CHECK and must never be reported as a match.

The parser is deliberately conservative: a listing is a MATCH only when there
is positive evidence of load-reduced + DDR4 + 64GB + speed (or a known part
number supplying those facts).

`extra` is a SHORT structured spec string from the adapter (e.g. the store's
spec chips "64GB 2666 MHz 4DRx4 Load Reduced"), never a full description:
long marketing text mentions RDIMMs/CPUs and would poison the evidence.
Hard rejects (for-parts, whole servers) look at the title only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import parts

MATCH = "match"
NEEDS_CHECK = "needs-check"
REJECT = "reject"

TARGET_GB = 64
MIN_SPEED = 2666

# PC4 bandwidth names -> data rate
_PC4_BANDWIDTH = {"17000": 2133, "19200": 2400, "21300": 2666, "23400": 2933, "25600": 3200}

FLAG_COUNT_AMBIGUOUS = "count-ambiguous"


@dataclass
class Compat:
    status: str
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    capacity_gb: int | None = None
    module_count: int = 1
    speed: int | None = None
    rank: str | None = None
    kind: str | None = None          # LRDIMM / RDIMM / AMBIGUOUS / None
    part: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == MATCH


# --------------------------------------------------------------------------- regexes
_RX_DDR_OTHER = re.compile(r"\b(?:DDR[2356]L?|PC[2356]L?-?\d{3,5}[A-Z]*)\b")
_RX_DDR4 = re.compile(r"\b(?:DDR4|PC4)\b|PC4-")
_RX_SODIMM = re.compile(r"\b(?:SO-?DIMMS?|LAPTOP|NOTEBOOK)\b")
_RX_UDIMM = re.compile(r"\b(?:UDIMMS?|UNBUFFERED|UN-BUFFERED|NON-?ECC|DESKTOP MEMORY)\b")
_RX_3DS = re.compile(r"\b3DS\b|\b8DR?X4\b|\bOCTAL[\s-]RANK\b")
_RX_NOT_RAM = re.compile(
    r"\b(?:XEON|EPYC|CPUS?|PROCESSORS?|MOTHERBOARD|BAREBONES?|HEATSINK|RISER)\b"
    r"|\bSERVER (?:W/|WITH)|\bDIMM BLANK|\bBLANK FILLER"
)
_RX_FOR_PARTS = re.compile(r"\b(?:FOR PARTS|NOT WORKING|BROKEN|AS-IS|AS IS|DEFECTIVE|UNTESTED|FAULTY)\b")
_RX_EQUIV = re.compile(r"\b(?:EQUIVALENT|REPLACEMENT FOR|3RD PARTY|THIRD PARTY|AFTERMARKET)\b|\bA-TECH\b")

# PC4-2666V-L, PC4-2933Y-LE2, PC4-3200AA-R, PC4-2666V-R/L, PC4-21300L, DDR4-2666V-L, PC4 -2933Y-U
_RX_PC4_CODE = re.compile(
    r"(?:PC4|DDR4)\s?-?\s?(\d{4,5})([A-Z]{0,2})(?![A-Z0-9])(?:-([A-Z]{1,3}(?:/[A-Z])?))?")
_RX_SPEED_MHZ = re.compile(r"\b(\d{4})\s?(?:MHZ|MT/S)\b")
_RX_LR_WORD = re.compile(r"\bLR-?DIMMS?\b|\bLOAD[\s-]?REDUCED\b|\bLR\s?DIMMS?\b|\bLRD\b")
_RX_R_WORD = re.compile(r"(?<![A-Z])RDIMMS?\b|\bR-DIMM\b")
_RX_AMBIG = re.compile(
    r"\bR\s?/\s?L\b|\bL\s?/\s?R\b|\bRDIMM\s*/\s*LRDIMM\b|\bLRDIMM\s*/\s*RDIMM\b|"
    r"\bRDIMM\s+(?:OR|AND|&)\s+LRDIMM\b|\bLRDIMM\s+(?:OR|AND|&)\s+RDIMM\b"
)
_RX_RANK = re.compile(r"\b([1248])\s?([DS])?R\s?X\s?([48])\b")
_RX_RANK_WORDS = re.compile(r"\b(QUAD|DUAL|SINGLE|OCTAL)[\s-]RANK\b")

_RX_NXSIZE = re.compile(r"\b(\d{1,3})\s?[X×*]\s?(\d{1,3})\s?GB\b")      # 4x64GB / 4 x 64GB
_RX_SIZEXN = re.compile(r"\b(\d{1,3})\s?GB\s?[X×*]\s?(\d{1,2})\b")      # 64GB x4 (ambiguous)
_RX_SIZE = re.compile(r"\b(\d{1,4})\s?(GB|TB)\b")
# unambiguous lot expressions
_RX_LOT = re.compile(
    r"\b(?:LOT|SET|KIT|PACK|BUNDLE|BOX)\s+OF\s+\(?(\d{1,3})\)?"
    r"|\b(\d{1,3})\s?(?:PCS|PIECES|PC LOT|PACK|-PACK|STICKS|MODULES|DIMMS)\b"
    r"|\bQTY[:\s]+(\d{1,3})\b|\bQUANTITY[:\s]+(\d{1,3})\b|\bLOT\s?(\d{1,3})\b"
    r"|\b(\d{1,3})\s?X\s+(?=(?:SAMSUNG|MICRON|HYNIX|SK|CRUCIAL|KINGSTON|HP|HPE|DELL|LENOVO|IBM|64GB))"
)
# "x4" / "X 4" standalone -- could be a count or the chip width; flagged
_RX_XN = re.compile(r"(?<![A-Z0-9])X\s?(\d{1,2})\b")


def _rank_from_words(t: str) -> str | None:
    m = _RX_RANK_WORDS.search(t)
    if not m:
        return None
    return {"QUAD": "4Rx4", "DUAL": "2Rx?", "SINGLE": "1Rx?", "OCTAL": "8Rx4"}[m.group(1)]


def _parse_capacity_and_count(t: str) -> tuple[int | None, int | None, bool]:
    """Return (module_gb, module_count_or_None, count_ambiguous)."""
    m = _RX_NXSIZE.search(t)
    if m:
        n, size = int(m.group(1)), int(m.group(2))
        if 1 <= n <= 128:
            return size, n, False
    m = _RX_SIZEXN.search(t)
    if m:
        size, n = int(m.group(1)), int(m.group(2))
        if 2 <= n <= 64:
            return size, n, n in (4, 8)
    sizes = []
    for m in _RX_SIZE.finditer(t):
        sizes.append(int(m.group(1)) * (1024 if m.group(2) == "TB" else 1))
    plausible = [s for s in sizes if s in (4, 8, 16, 32, 64, 128, 256)]
    if not plausible:
        return None, None, False
    module = min(plausible)
    totals = [s for s in sizes if s > module and s % module == 0]
    count = max(totals) // module if totals else None
    return module, count, False


def _parse_lot(t: str) -> tuple[int | None, bool]:
    for m in _RX_LOT.finditer(t):
        for g in m.groups():
            if g:
                n = int(g)
                if 2 <= n <= 128:
                    return n, False
    for m in _RX_XN.finditer(t):
        n = int(m.group(1))
        if 2 <= n <= 64:
            return n, n in (4, 8)
    return None, False


def _pc4_codes(t: str):
    return list(_RX_PC4_CODE.finditer(t))


def parse_title(title: str, extra: str = "") -> Compat:
    """Classify a listing title (plus optional short structured spec text)."""
    tt = re.sub(r"\s+", " ", title.upper()).strip()
    t = re.sub(r"\s+", " ", f"{title} {extra}".upper()).strip()
    c = Compat(status=REJECT)

    pinfo = parts.lookup(t)
    if pinfo:
        c.part = pinfo.part
        if not pinfo.verified and pinfo.kind == "LRDIMM" and pinfo.capacity_gb == 64:
            c.flags.append("part-variant-not-verified")

    # ---- hard rejects ------------------------------------------------------
    if _RX_FOR_PARTS.search(tt):
        return _rej(c, "for-parts/untested/as-is")
    if _RX_NOT_RAM.search(tt):
        return _rej(c, "not a bare memory module (server/CPU/board)")
    if _RX_DDR_OTHER.search(t) and not _RX_DDR4.search(t):
        return _rej(c, "not DDR4")
    if not _RX_DDR4.search(t) and not pinfo:
        return _rej(c, "DDR4 not stated")
    if _RX_SODIMM.search(t):
        return _rej(c, "SODIMM")
    if _RX_3DS.search(t) or (pinfo and pinfo.kind == "LRDIMM-3DS"):
        return _rej(c, "3DS / octal-rank")

    # ---- capacity / count --------------------------------------------------
    module_gb, count, amb1 = _parse_capacity_and_count(t)
    if module_gb is None and pinfo and pinfo.capacity_gb:
        module_gb = pinfo.capacity_gb
    if pinfo and pinfo.capacity_gb and module_gb and pinfo.capacity_gb != module_gb:
        if module_gb % pinfo.capacity_gb == 0 and count is None:
            count = module_gb // pinfo.capacity_gb   # "256GB HMAA8GL7..." kit
        module_gb = pinfo.capacity_gb
    c.capacity_gb = module_gb
    lot, amb2 = _parse_lot(t)
    ambiguous = False
    if count and lot and count != lot:
        c.flags.append(f"count-conflict({count} vs {lot})")
        c.module_count = min(count, lot)       # conservative: fewer modules = higher unit price
    else:
        c.module_count = count or lot or 1
        ambiguous = (amb1 if count else amb2) if (count or lot) else False
    if ambiguous and c.module_count > 1:
        c.flags.append(FLAG_COUNT_AMBIGUOUS)
    if module_gb is None:
        return _rej(c, "capacity not stated")
    if module_gb != TARGET_GB:
        return _rej(c, f"{module_gb}GB module (need {TARGET_GB}GB)")

    # ---- buffer type -------------------------------------------------------
    codes = _pc4_codes(t)
    suffixes = [m.group(3) for m in codes if m.group(3)]
    lr_code = any(s.startswith("L") for s in suffixes) or any(
        (not m.group(3)) and m.group(2) == "L" for m in codes)       # PC4-21300L
    r_code = any(s.startswith("R") and "/" not in s for s in suffixes)
    u_code = any(s.startswith(("U", "E")) for s in suffixes)
    slash_code = any("/" in s for s in suffixes)
    lr_word = bool(_RX_LR_WORD.search(t))
    lr_part = pinfo is not None and pinfo.kind == "LRDIMM"
    lr_ev = lr_word or lr_code or lr_part
    r_word = bool(_RX_R_WORD.search(t))
    r_part = pinfo is not None and pinfo.kind == "RDIMM"
    unbuffered = bool(_RX_UDIMM.search(t)) or u_code

    if unbuffered and not lr_ev:
        return _rej(c, "UDIMM/unbuffered")
    if _RX_AMBIG.search(t) or slash_code:
        c.kind = "AMBIGUOUS"
        return _check(c, "RDIMM/LRDIMM ambiguous in title")
    if lr_ev and (r_code or r_word or r_part or unbuffered):
        c.kind = "AMBIGUOUS"
        return _check(c, "conflicting RDIMM/UDIMM and LRDIMM evidence")
    if r_code or r_word or r_part:
        c.kind = "RDIMM"
        return _rej(c, "RDIMM (registered, not load-reduced)")
    if not lr_ev:
        if re.search(r"\bREG(?:ISTERED)?\b|\bECC\b|\bSERVER\b|\bBUFFERED\b", t):
            c.kind = "RDIMM?"
            return _check(c, "registered/ECC but load-reduced not stated")
        return _rej(c, "buffer type not stated")
    c.kind = "LRDIMM"

    # ---- speed ---------------------------------------------------------
    speeds = []
    for m in codes:
        num = m.group(1)
        sp = _PC4_BANDWIDTH.get(num) or (int(num) if len(num) == 4 else None)
        if sp and 1600 <= sp <= 4800:
            speeds.append(sp)
    if not speeds:
        speeds = [int(m.group(1)) for m in _RX_SPEED_MHZ.finditer(t) if 1600 <= int(m.group(1)) <= 4800]
    speed = min(speeds) if speeds else None
    if pinfo and pinfo.speed:
        if speed and pinfo.speed != speed:
            c.flags.append(f"speed-conflict(title {speed} vs part {pinfo.speed})")
            speed = min(speed, pinfo.speed)
        elif speed is None:
            speed = pinfo.speed
    c.speed = speed
    if speed is None:
        return _check(c, "speed not stated")
    if speed < MIN_SPEED:
        return _rej(c, f"speed {speed} < {MIN_SPEED}")
    if speed > MIN_SPEED:
        c.flags.append(f"{speed} (runs at 2666)")

    # ---- rank ------------------------------------------------------------
    m = _RX_RANK.search(t)
    if m:
        c.rank = f"{m.group(1)}{m.group(2) or ''}Rx{m.group(3)}"
    else:
        c.rank = _rank_from_words(t) or (pinfo.rank if pinfo else None)
    if c.rank:
        if c.rank.startswith("8"):
            return _rej(c, "octal-rank (3DS)")
        if c.rank.startswith("1"):
            return _rej(c, "single-rank 64GB LRDIMM is implausible")
        if c.rank.startswith("2"):
            c.flags.append(f"{c.rank} (preferred rank is 4DRx4; mixing ranks)")
        if c.rank.endswith("x8"):
            c.flags.append("x8 organisation")
    else:
        c.flags.append("rank-unknown")

    if _RX_EQUIV.search(t):
        c.flags.append("third-party equivalent")
    c.status = MATCH
    return c


def _rej(c: Compat, why: str) -> Compat:
    c.status = REJECT
    c.reasons.append(why)
    return c


def _check(c: Compat, why: str) -> Compat:
    c.status = NEEDS_CHECK
    c.reasons.append(why)
    return c
