"""One watch cycle + the long-running loop with near-end auction re-checks."""
from __future__ import annotations

import heapq
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import adapters as adapters_mod
from . import digest, notify
from .config import Config
from .http import Blocked, PoliteClient
from .models import Listing
from .notify import Alert
from .parser import parse_title
from .pricing import V_MATCH, V_NEEDS_CHECK, V_SHIP_HIGH, evaluate
from .store import Store, iso, now_utc, parse_iso

log = logging.getLogger(__name__)
ALERTABLE = (V_MATCH, V_NEEDS_CHECK, V_SHIP_HIGH)


def decide(store: Store, listing: Listing, verdict, cfg: Config, now: datetime) -> str | None:
    """Dedup rule: alert once per (item, verdict); re-alert on a price drop of at least
    `price_drop_min` per module, and once more for a matching auction ending within the hour."""
    if verdict.verdict not in ALERTABLE or not listing.available:
        return None
    if listing.is_auction and listing.end_time is not None and listing.end_time <= now:
        return None                                   # already ended
    ending = (verdict.verdict == V_MATCH and listing.is_auction and listing.end_time is not None
              and timedelta(0) < listing.end_time - now <= timedelta(minutes=cfg.ending_soon_minutes)
              and not store.has_alert_kind(listing.key, "ending-soon"))
    prior = store.last_alert(listing.key, verdict.verdict)
    if prior is None:
        return "ending-soon" if ending else "new"
    ppm = verdict.price_per_module
    if ppm is not None and prior["ppm"] is not None and ppm <= prior["ppm"] - cfg.price_drop_min:
        return "price-drop"
    return "ending-soon" if ending else None


def make_alert(listing, compat, verdict, kind, cfg, now) -> Alert:
    n = max(1, compat.module_count)
    return Alert(key=listing.key, kind=kind, verdict=verdict.verdict, title=listing.title,
                 url=listing.url, source=listing.source, price_per_module=verdict.price_per_module,
                 shipping_per_module=verdict.shipping_per_module, module_count=n,
                 total_price=listing.price, shipping_total=listing.shipping,
                 buying_options=listing.buying_options, end_time=iso(listing.end_time),
                 bid_count=listing.bid_count, flags=compat.flags, reasons=compat.reasons,
                 notes=verdict.notes, cap=cfg.price_cap_per_module, ts=iso(now))


def process(listings, store, cfg, notifiers, now, dry_run) -> list[Alert]:
    sent = []
    for x in listings:
        compat = parse_title(x.title, x.extra)
        v = evaluate(x, compat, cfg.price_cap_per_module, cfg.shipping_max_per_module)
        kind = decide(store, x, v, cfg, now)     # decide BEFORE upsert/record
        store.upsert(x, compat, v, now)
        if kind:
            a = make_alert(x, compat, v, kind, cfg, now)
            for nt in notifiers:
                try:
                    nt.send(a, dry_run=dry_run)
                except Exception as e:     # one broken notifier must not kill the cycle
                    log.warning("notifier %s failed: %s", nt.name, e)
            store.record_alert(x.key, kind, v.verdict, v.price_per_module, now)
            sent.append(a)
    return sent


def _ebay(adapters):
    return next((a for a in adapters if a.name == "ebay" and a.enabled), None)


def settle_ended(store, adapters, now, use_api: bool) -> int:
    """Record outcomes for compatible auctions whose end time has passed."""
    eb = _ebay(adapters)
    n = 0
    for it in store.open_auctions(now):
        end = parse_iso(it["end_time"])
        if not end or end > now:
            continue
        final, bids, method = it["price"], it["bid_count"], "last-seen-before-end"
        if use_api and eb is not None and eb.has_keys and it["source"] == "ebay":
            try:
                res = eb.get_item(it["item_id"])
                if isinstance(res, Listing) and res.price is not None:
                    final, bids, method = res.price, res.bid_count, "api-after-end"
            except Exception as e:
                log.info("post-end getItem failed for %s: %s", it["key"], e)
        store.mark_ended(it["key"], final, bids, method, end)
        n += 1
    return n


def run_cycle(cfg: Config, store: Store, adapters, notifiers, *, dry_run=False,
              fixtures: Path | None = None, client: PoliteClient | None = None,
              now: datetime | None = None) -> list[Alert]:
    now = now or now_utc()
    client = client or PoliteClient(contact=cfg.notify.get("contact"))
    alerts: list[Alert] = []
    for ad in adapters:
        if not ad.enabled:
            store.source_run(ad.name, "disabled", "", 0, now)
            continue
        if fixtures is not None:
            if not ad.fixture_name():
                store.source_run(ad.name, "skipped", "no fixture configured", 0, now)
                continue
        elif ad.needs_keys and (dry_run or not getattr(ad, "has_keys", False)):
            store.source_run(ad.name, "skipped",
                             "dry-run" if dry_run else "no API keys (EBAY_CLIENT_ID/SECRET)", 0, now)
            continue
        try:
            got = ad.fetch_fixture(fixtures) if fixtures is not None else ad.fetch(client)
        except Blocked as e:
            log.warning("[%s] %s", ad.name, e)
            store.source_run(ad.name, "blocked", str(e)[:200], 0, now)
            continue
        except Exception as e:
            log.exception("[%s] failed", ad.name)
            store.source_run(ad.name, "error", f"{type(e).__name__}: {e}"[:200], 0, now)
            continue
        alerts += process(got, store, cfg, notifiers, now, dry_run)
        store.source_run(ad.name, "ok", "fixture" if fixtures else "", len(got), now)
        log.info("[%s] %d listings", ad.name, len(got))
    settle_ended(store, adapters, now, use_api=fixtures is None and not dry_run)
    digest.write(store, cfg, iso(now))
    return alerts


def loop(cfg: Config, store: Store, adapters, notifiers, *, dry_run=False) -> None:
    """Main cycle every interval (>= 15 min) plus, for compatible eBay auctions, one
    API re-check `final_check_minutes` before the end and one shortly after it."""
    client = PoliteClient(contact=cfg.notify.get("contact"))
    events: list[tuple[float, str, str]] = []      # (epoch, kind, key)
    scheduled: set[tuple[str, str]] = set()
    next_cycle = time.time()
    while True:
        now_ep = time.time()
        if now_ep >= next_cycle:
            run_cycle(cfg, store, adapters, notifiers, dry_run=dry_run, client=client)
            next_cycle = now_ep + cfg.interval_minutes * 60
            eb = _ebay(adapters)
            if eb is not None and eb.has_keys and not dry_run:
                horizon = next_cycle + cfg.final_check_minutes * 60
                for it in store.open_auctions(now_utc()):
                    end = parse_iso(it["end_time"])
                    if not end or end.timestamp() > horizon:
                        continue
                    for kind, at in (("final-check", end.timestamp() - cfg.final_check_minutes * 60),
                                     ("settle", end.timestamp() + 120)):
                        if (kind, it["key"]) not in scheduled and at > now_ep:
                            heapq.heappush(events, (at, kind, it["key"]))
                            scheduled.add((kind, it["key"]))
        while events and events[0][0] <= time.time():
            _, kind, key = heapq.heappop(events)
            eb = _ebay(adapters)
            it = store.item(key)
            if it is None or eb is None:
                continue
            try:
                if kind == "final-check":
                    res = eb.get_item(it["item_id"])
                    if isinstance(res, Listing):
                        process([res], store, cfg, notifiers, now_utc(), dry_run)
                else:
                    settle_ended(store, adapters, now_utc(), use_api=True)
                digest.write(store, cfg, iso(now_utc()))
            except Exception as e:
                log.warning("%s for %s failed: %s", kind, key, e)
        wake = min([next_cycle] + [e[0] for e in events[:1]])
        time.sleep(max(5.0, min(wake - time.time(), 300.0)))


def build_all(cfg: Config, data_dir: Path | None = None):
    data_dir = data_dir or cfg.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / "ram-watch.sqlite")
    store.seed_reference(cfg.reference_prices)
    ads = adapters_mod.build(cfg.sources)
    nts = notify.build(cfg.notify, data_dir)
    return store, ads, nts
