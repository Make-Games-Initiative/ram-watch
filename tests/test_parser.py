"""Parser tests on real-world-style listing titles.

All titles are written for these tests, modelled on common listing patterns
(part numbers, PC4 speed codes, rank notation, lot and kit phrasing).
"""
import pytest

from ram_watch.parser import MATCH, NEEDS_CHECK, REJECT, FLAG_COUNT_AMBIGUOUS, parse_title

# (title, expected status, expected module count or None, flag substring that must appear or None)
CASES = [
    # ---------------- matches ----------------
    ("Micron 64GB 4DRx4 PC4-2666V-L DDR4 LRDIMM MTA72ASS8G72LZ-2G6J2", MATCH, 1, None),
    # long descriptive store-style title
    ("MTA72ASS8G72LZ-2G6B2QG Micron 64GB DDR4-2666v-L PC4-21300 Load Reduced 4DRX4 CL19 "
     "1.2V 288-Pin Server Memory Lrdimm (Used)", MATCH, 1, None),
    # 2933 bin of the hynix part
    ("SK Hynix HMAA8GL7CPR4N-WM 64GB 4DRx4 PC4-2933Y-L", MATCH, 1, "2933"),
    ("Samsung 64GB DDR4 2666 Server LRDIMM RAM 4DRx4 PC4-21300 M386A8K40BM2-CTD 288pin", MATCH, 1, None),
    ("Samsung 64GB 4DRx4 PC4-2666V LRDIMM M386A8K40CM2-CTD M386A8K40BM2-CTD Memory RAM", MATCH, 1, None),
    ("SK hynix 64GB DDR4 SDRAM LRDIMM RAM Memory Module (HMAA8GL7AMR4N-VK)", MATCH, 1, None),
    ("SK HYNIX 64GB PC4-21300 DDR4-2666V-L LOAD REDUCED ECC 4DRX4 CL19 288 PIN 1.20V MEMORY MODULE",
     MATCH, 1, None),
    ("Crucial 64GB DDR4 2666 ECC Reg LRDIMM CT64G4LFQ4266 Quad Rank", MATCH, 1, None),
    ("HPE 64GB (1x64GB) Quad Rank x4 DDR4-2666 CAS-19-19-19 Load Reduced Memory Kit 815101-B21",
     MATCH, 1, None),
    ("Lot of 10 Samsung 64GB 4DRx4 PC4-2666V-LD2-12 LRDIMM Server Memory M386A8K40BM2-CTD7Y",
     MATCH, 10, None),
    ("256GB (4x64GB) DDR4 2666MHz PC4-21300 ECC LRDIMM Load Reduced 4DRx4 Server RAM", MATCH, 4, None),
    ("4x 64GB Micron MTA72ASS8G72LZ-2G6D2SG PC4-2666V-LE2-11 Load Reduced 256GB", MATCH, 4, None),
    ("512GB Kit 8 x 64GB PC4-2933Y-L LRDIMM Samsung M386A8K40CM2-CVF 4DRx4", MATCH, 8, "2933"),
    ("Samsung 64GB 4DRx4 PC4-3200AA-L LRDIMM DDR4 ECC Load Reduced", MATCH, 1, "3200"),
    # 2DRx4 LRDIMM -> match but flagged
    ("Samsung 64GB 2DRx4 PC4-2933Y-L DDR4 LRDIMM Load Reduced Server Memory", MATCH, 1, "2DRx4"),
    # third-party equivalent
    ("64GB PC4-2666 LRDIMM Server RAM - Replacement for Samsung M386A8K40BM2-CTD7Q", MATCH, 1,
     "third-party"),
    ("Dell 64GB DDR4-2666 LRDIMM Server RAM Memory", MATCH, 1, "rank-unknown"),
    # count from "x4" suffix -> match flagged ambiguous (pricing decides)
    ("Micron 64GB PC4-2666V-L LRDIMM 4DRx4 x4", MATCH, 4, FLAG_COUNT_AMBIGUOUS),
    ("(4 pcs) Hynix 64GB 4DRx4 PC4-2666V-L HMAA8GL7AMR4N-VK", MATCH, 4, None),
    ("1TB (16 x 64GB) PC4-2666V-L LRDIMM 4DRx4 DDR4 Memory Kit", MATCH, 16, None),
    # ---------------- needs-check ----------------
    ("64GB DDR4 PC4-2666V-R/L ECC Server Memory 4DRx4", NEEDS_CHECK, 1, None),
    ("Samsung 64GB DDR4 2666 RDIMM/LRDIMM ECC Server RAM", NEEDS_CHECK, 1, None),
    ("Samsung 64GB DDR4 2666MHz ECC Registered Server Memory", NEEDS_CHECK, 1, None),
    ("64GB PC4-2666V-R LRDIMM Load Reduced 4DRx4", NEEDS_CHECK, 1, None),
    ("Micron 64GB DDR4 LRDIMM Load Reduced Server Memory", NEEDS_CHECK, 1, None),   # speed missing
    # ---------------- rejects ----------------
    # RDIMM
    ("Samsung M393A4K40DB3-CWEGY 32GB 2Rx4 DDR4 PC4-3200AA-R ECC REG RDIMM", REJECT, 1, None),
    ("Samsung 64GB 2Rx4 PC4-2933Y-R DDR4 ECC Registered RDIMM M393A8G40MB2-CVF", REJECT, 1, None),
    ("Hynix 64GB PC4-3200AA-R 2Rx4 DDR4 RDIMM HMAA8GR7AJR4N-XN", REJECT, 1, None),
    # UDIMM
    ("HMA82GU6CJR8N-WM Hynix 16GB 2Rx8 PC4 -2933Y-U DDR4 Desktop UDIMM", REJECT, 1, None),
    ("Crucial 64GB DDR4 3200 SODIMM Laptop Memory 2x32GB", REJECT, None, None),
    ("Samsung 128GB 4DRx4 PC4-2666V-L 3DS LRDIMM M386AAG40MMB-CVF", REJECT, 1, None),
    ("Hynix 128GB 8DRx4 PC4-2933Y-L HMABAGL7ABR4N-WM", REJECT, 1, None),
    ("Samsung 32GB 2Rx4 PC4-2666V-L LRDIMM M386A4K40BB0-CRC", REJECT, 1, None),
    ("Crucial 64GB DDR4 2400 LRDIMM CT64G4LFQ424A Quad Rank", REJECT, 1, None),
    ("Samsung 64GB 4Rx4 PC4-2400T-L LRDIMM DDR4", REJECT, 1, None),
    ("Samsung 64GB DDR3 PC3L-12800L LRDIMM 1600MHz", REJECT, 1, None),
    ("Samsung 64GB DDR5 4800 RDIMM ECC M321R8GA0BB0-CQK", REJECT, 1, None),
    ("Dell PowerEdge R740 Server w/ 2x Xeon Gold 6148 512GB (8x64GB) LRDIMM", REJECT, None, None),
    ("FOR PARTS Samsung 64GB 4DRx4 PC4-2666V-L LRDIMM not working", REJECT, 1, None),
    # lot of RDIMMs
    ("Lot of 128 Hynix 8GB 1Rx8 PC4-3200AA-R HMA81GR7CJR8N-XN RDIMM (1TB total) (8GB DDR4 R)",
     REJECT, 128, None),
    ("8GB PC4 (DDR4) 2133 MHz 2133P-E 2Rx8 Memory - KVR21E15D8/8I - KINGSTON - ECC Unbuffered",
     REJECT, 1, None),
    ("Kingston 64GB DDR4 3200 Non-ECC UDIMM 2x32GB Desktop", REJECT, None, None),
]


@pytest.mark.parametrize("title,status,count,flag", CASES, ids=[c[0][:60] for c in CASES])
def test_titles(title, status, count, flag):
    c = parse_title(title)
    assert c.status == status, (c.status, c.reasons, c.flags)
    if count is not None:  # early hard-rejects don't parse counts
        assert c.module_count == count, (c.module_count, c.flags)
    if flag:
        assert any(flag in f for f in c.flags), c.flags


def test_case_count():
    assert len(CASES) >= 30


def test_known_part_supplies_missing_facts():
    c = parse_title("Micron MTA72ASS8G72LZ-2G6J2 server memory")
    assert c.status == MATCH
    assert c.capacity_gb == 64 and c.speed == 2666 and c.rank == "4DRx4"


def test_unverified_crucial_variant_flagged():
    c = parse_title("Crucial CT64G4LFQ426A 64GB DDR4 LRDIMM")
    assert c.status == MATCH
    assert "part-variant-not-verified" in c.flags


def test_extra_specs_fill_in():
    # pcserverandparts style: title lacks the buffer type, spec chips give it
    c = parse_title("Samsung 64GB DDR4 2666 Memory M386A8K40BM2-CTD", extra="64GB 2666 MHz 4DRx4")
    assert c.status == MATCH


def test_needs_check_never_ok():
    c = parse_title("64GB DDR4 PC4-2666V-R/L ECC")
    assert c.status == NEEDS_CHECK and not c.ok
