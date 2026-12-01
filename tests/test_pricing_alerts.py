import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ram_watch import adapters as adapters_mod
from ram_watch.adapters.ebay import summary_to_listing
from ram_watch.config import Config
from ram_watch.models import Listing
from ram_watch.notify import JsonlNotifier, rocketchat_payload
from ram_watch.parser import parse_title
from ram_watch.pricing import V_MATCH, V_NEEDS_CHECK, V_OVER, V_REJECT, V_SHIP_HIGH, evaluate
from ram_watch.runner import run_cycle
from ram_watch.store import Store

FIX = Path(__file__).parent / "fixtures"
GOOD = "Micron 64GB 4DRx4 PC4-2666V-L DDR4 LRDIMM MTA72ASS8G72LZ-2G6J2"


def L(title=GOOD, price=200.0, ship=10.0, **kw):
    return Listing(source="t", item_id=kw.pop("item_id", "1"), title=title, url="https://x/1",
                   price=price, shipping=ship, **kw)


def ev(listing):
    return evaluate(listing, parse_title(listing.title), 250.0, 40.0)


# ------------------------------------------------------------- price rule
def test_cap_excludes_shipping():
    v = ev(L(price=245.0, ship=30.0))          # 275 incl. shipping, but item price 245 <= 250
    assert v.verdict == V_MATCH and v.price_per_module == 245.0 and v.shipping_per_module == 30.0


def test_over_cap():
    assert ev(L(price=251.0, ship=0)).verdict == V_OVER


def test_ship_high_is_not_a_match():
    v = ev(L(price=200.0, ship=41.0))
    assert v.verdict == V_SHIP_HIGH


def test_ship_exactly_at_limit_ok():
    assert ev(L(price=200.0, ship=40.0)).verdict == V_MATCH


def test_unknown_shipping_still_matches_but_noted():
    v = ev(L(price=200.0, ship=None))
    assert v.verdict == V_MATCH and "shipping unknown" in v.notes


def test_lot_divides_price_and_shipping():
    v = ev(L(title="Lot of 4 " + GOOD, price=960.0, ship=100.0))
    assert v.verdict == V_MATCH and v.price_per_module == 240.0 and v.shipping_per_module == 25.0


def test_lot_shipping_high_per_module():
    v = ev(L(title="4x64GB " + GOOD, price=800.0, ship=200.0))   # 50/module shipping
    assert v.verdict == V_SHIP_HIGH


def test_auction_cap_on_current_bid_not_bid_plus_shipping():
    x = L(price=240.0, ship=25.0, buying_options=["AUCTION"])
    assert ev(x).verdict == V_MATCH


def test_ambiguous_x4_count_downgrades_to_needs_check():
    v = ev(L(title="Micron 64GB PC4-2666V-L LRDIMM 4DRx4 x4", price=600.0, ship=0))
    assert v.verdict == V_NEEDS_CHECK


def test_ambiguous_x4_but_cheap_anyway_is_match():
    v = ev(L(title="Micron 64GB PC4-2666V-L LRDIMM 4DRx4 x4", price=240.0, ship=0))
    assert v.verdict == V_MATCH


def test_reject_stays_reject_even_if_cheap():
    v = ev(L(title="Samsung 64GB 2Rx4 PC4-2933Y-R RDIMM", price=50.0))
    assert v.verdict == V_REJECT


def test_needs_check_under_cap():
    assert ev(L(title="64GB DDR4 PC4-2666V-R/L ECC", price=100.0)).verdict == V_NEEDS_CHECK


# ------------------------------------------------------------- eBay normalisation
def test_ebay_summary_auction_uses_current_bid_and_shipping():
    data = json.loads((FIX / "ebay_search.json").read_text())
    x = summary_to_listing(data["itemSummaries"][0])
    assert x.is_auction and x.price == 180.0 and x.shipping == 12.0 and x.bid_count == 7
    assert x.end_time == datetime(2026, 10, 27, 20, 30, tzinfo=timezone.utc)
    free = summary_to_listing(data["itemSummaries"][3])
    assert free.shipping == 0.0
    calc = summary_to_listing(data["itemSummaries"][6])
    assert calc.shipping is None


# ------------------------------------------------------------- store adapters on synthetic fixtures
def test_pcserverandparts_fixture_parses_cards():
    ad = adapters_mod.REGISTRY["pcserverandparts"]({"fixture": "pcserverandparts_ddr4.html"})
    got = {x.item_id: x for x in ad.fetch_fixture(FIX)}
    # Cards without data-name or data-entity-id are skipped.
    assert sorted(got) == ["1001", "1002", "1003", "1004", "1005"]
    assert all(x.title and x.url.startswith("https://example.com/store/") for x in got.values())
    assert all(x.buying_options == ["STORE"] and x.shipping is None for x in got.values())
    assert got["1001"].price == 219.99 and got["1005"].price is None  # empty price -> None
    # Spec chips + eyebrow feed the parser's extra text.
    assert "Load Reduced Registered ECC" in got["1001"].extra and "4DRx4" in got["1001"].extra
    status = {k: parse_title(x.title, x.extra).status for k, x in got.items()}
    assert status["1001"] == "match" and status["1002"] == "match"
    assert status["1003"] == "reject" and status["1004"] == "reject"


def test_atech_fixture():
    ad = adapters_mod.REGISTRY["atech"]({"fixture": "atech_suggest.json"})
    got = ad.fetch_fixture(FIX)
    assert len(got) == 5
    # URLs are rebuilt from the path only, so query strings and foreign hosts are dropped.
    assert got[0].url == "https://atechmemory.com/products/example-64gb-ddr4-2666-lrdimm-a"
    assert all(x.url.startswith("https://atechmemory.com/products/") for x in got)
    assert got[4].item_id == "example-no-price-e" and got[4].price is None  # falls back to handle
    assert got[1].price == 229.5 and got[2].available is False
    assert all(x.condition == "New (third-party)" for x in got)
    assert [parse_title(x.title).status for x in got[:4]] == ["match", "match", "match", "reject"]


def test_jsonld_fixture_product_page():
    ad = adapters_mod.REGISTRY["jsonld"]({"fixture": "jsonld_product.html",
                                          "urls": ["https://example.com/product/3001"]})
    got = ad.fetch_fixture(FIX)
    # Breadcrumb/Organization nodes, invalid JSON and non-USD offers are ignored.
    assert len(got) == 1 and got[0].price == 595.0
    x = got[0]
    assert x.url == "https://example.com/product/3001" and x.available
    assert x.title.startswith("M386A8K40BM2-CTD ") and x.condition == "RefurbishedCondition"
    assert parse_title(x.title).status == "match"


# ------------------------------------------------------------- end-to-end cycle + dedup
@pytest.fixture
def env(tmp_path):
    cfg = Config(data_dir=tmp_path, sources={"ebay": {"fixture": "ebay_search.json"}})
    store = Store(tmp_path / "s.sqlite")
    ads = adapters_mod.build(cfg.sources)
    nts = [JsonlNotifier(tmp_path)]
    return cfg, store, ads, nts


T0 = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)


def test_cycle_alert_kinds_and_dedup(env, tmp_path):
    cfg, store, ads, nts = env
    a1 = run_cycle(cfg, store, ads, nts, fixtures=FIX, now=T0)
    by = {a.key.split("|")[1]: a for a in a1}
    assert by["100000000001"].verdict == "match"           # auction 180 bid
    assert by["100000000002"].verdict == "match"           # lot 4 -> 220/module
    assert by["100000000002"].module_count == 4
    assert by["100000000003"].verdict == "ship-high"
    assert by["100000000004"].verdict == "needs-check"
    assert by["100000000006"].verdict == "needs-check"     # x4 ambiguous
    assert "100000000005" not in by                         # RDIMM
    assert "100000000007" not in by                         # auction already ended
    assert "Gixen" in by["100000000001"].recommendation
    assert "$250.00/module" in by["100000000001"].recommendation
    # second identical cycle: dedup -> nothing new
    a2 = run_cycle(cfg, store, ads, nts, fixtures=FIX, now=T0 + timedelta(minutes=30))
    assert a2 == []
    # auction 1 ends 20:30; at 19:45 it should re-alert once as ending-soon
    a3 = run_cycle(cfg, store, ads, nts, fixtures=FIX, now=datetime(2026, 10, 27, 19, 45, tzinfo=timezone.utc))
    assert [a.kind for a in a3] == ["ending-soon"]
    a4 = run_cycle(cfg, store, ads, nts, fixtures=FIX, now=datetime(2026, 10, 27, 20, 0, tzinfo=timezone.utc))
    assert a4 == []
    lines = (tmp_path / "alerts.jsonl").read_text().strip().splitlines()
    assert len(lines) == len(a1) + 1
    assert (tmp_path / "digest.html").is_file() and (tmp_path / "digest.md").is_file()


def test_price_drop_realerts(env):
    cfg, store, ads, nts = env
    from ram_watch.runner import process
    x = L(price=240.0, ship=5.0)
    assert [a.kind for a in process([x], store, cfg, nts, T0, False)] == ["new"]
    assert process([L(price=239.5, ship=5.0)], store, cfg, nts, T0, False) == []   # < $1 drop
    assert [a.kind for a in process([L(price=230.0, ship=5.0)], store, cfg, nts, T0, False)] == ["price-drop"]


def test_ended_auction_outcome_recorded(env):
    cfg, store, ads, nts = env
    run_cycle(cfg, store, ads, nts, fixtures=FIX, now=T0)       # item 7 ended at 09:00 < T0
    outs = {o["key"]: o for o in store.outcomes()}
    o = outs["ebay:v1|100000000007|0"]
    assert o["final_price"] == 232.50 and o["method"] == "last-seen-before-end"
    # item 1 ends later -> no outcome yet
    assert "ebay:v1|100000000001|0" not in outs
    run_cycle(cfg, store, ads, nts, fixtures=FIX, now=datetime(2026, 10, 28, tzinfo=timezone.utc))
    assert "ebay:v1|100000000001|0" in {o["key"] for o in store.outcomes()}


def test_rocketchat_payload_shape(env):
    cfg, store, ads, nts = env
    a = run_cycle(cfg, store, ads, nts, fixtures=FIX, now=T0)[0]
    p = rocketchat_payload(a)
    assert p["text"] and p["attachments"][0]["title_link"].startswith("https://www.ebay.com/itm/")
    json.dumps(p)
