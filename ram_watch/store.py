"""SQLite state: items, price observations, auction outcomes, alert dedup."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  key TEXT PRIMARY KEY, source TEXT, item_id TEXT, title TEXT, url TEXT,
  first_seen TEXT, last_seen TEXT, price REAL, shipping REAL, module_count INTEGER,
  ppm REAL, spm REAL, verdict TEXT, compat TEXT, flags TEXT, reasons TEXT, notes TEXT,
  buying TEXT, end_time TEXT, bid_count INTEGER, available INTEGER DEFAULT 1,
  ended INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS observations (
  key TEXT, ts TEXT, price REAL, shipping REAL, ppm REAL, bid_count INTEGER, note TEXT
);
CREATE INDEX IF NOT EXISTS obs_key ON observations(key, ts);
CREATE TABLE IF NOT EXISTS outcomes (
  key TEXT PRIMARY KEY, ended_at TEXT, final_price REAL, final_ppm REAL, shipping REAL,
  module_count INTEGER, bid_count INTEGER, method TEXT, title TEXT, url TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
  key TEXT, kind TEXT, verdict TEXT, ts TEXT, ppm REAL
);
CREATE INDEX IF NOT EXISTS alerts_key ON alerts(key, verdict);
CREATE TABLE IF NOT EXISTS source_runs (
  source TEXT PRIMARY KEY, ts TEXT, status TEXT, detail TEXT, n INTEGER
);
"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime | None) -> str | None:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds") if d else None


def parse_iso(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.commit()
        self.db.close()

    # ------------------------------------------------------------- items
    def upsert(self, listing, compat, verdict, ts: datetime) -> None:
        row = self.db.execute("SELECT key FROM items WHERE key=?", (listing.key,)).fetchone()
        vals = dict(
            key=listing.key, source=listing.source, item_id=listing.item_id, title=listing.title,
            url=listing.url, last_seen=iso(ts), price=listing.price, shipping=listing.shipping,
            module_count=compat.module_count, ppm=verdict.price_per_module,
            spm=verdict.shipping_per_module, verdict=verdict.verdict, compat=compat.status,
            flags=json.dumps(compat.flags), reasons=json.dumps(compat.reasons),
            notes=json.dumps(verdict.notes), buying=json.dumps(listing.buying_options),
            end_time=iso(listing.end_time), bid_count=listing.bid_count,
            available=int(listing.available),
        )
        if row is None:
            vals["first_seen"] = iso(ts)
            cols = ",".join(vals)
            self.db.execute(f"INSERT INTO items ({cols}) VALUES ({','.join('?' * len(vals))})",
                            tuple(vals.values()))
        else:
            sets = ",".join(f"{k}=?" for k in vals if k != "key")
            self.db.execute(f"UPDATE items SET {sets} WHERE key=?",
                            tuple(v for k, v in vals.items() if k != "key") + (listing.key,))
        last = self.db.execute("SELECT price, shipping, bid_count FROM observations WHERE key=? "
                               "ORDER BY ts DESC LIMIT 1", (listing.key,)).fetchone()
        if last is None or (last["price"], last["shipping"], last["bid_count"]) != (
                listing.price, listing.shipping, listing.bid_count):
            self.db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                            (listing.key, iso(ts), listing.price, listing.shipping,
                             verdict.price_per_module, listing.bid_count, None))
        self.db.commit()

    def item(self, key: str):
        return self.db.execute("SELECT * FROM items WHERE key=?", (key,)).fetchone()

    def items(self, where: str = "1=1", args=()):
        return self.db.execute(f"SELECT * FROM items WHERE {where} ORDER BY ppm", args).fetchall()

    def open_auctions(self, now: datetime):
        rows = self.db.execute("SELECT * FROM items WHERE ended=0 AND end_time IS NOT NULL "
                               "AND buying LIKE '%AUCTION%' AND compat IN ('match','needs-check')"
                               ).fetchall()
        return rows

    def mark_ended(self, key: str, final_price, bid_count, method: str, ended_at: datetime):
        it = self.item(key)
        if it is None:
            return
        n = it["module_count"] or 1
        self.db.execute("UPDATE items SET ended=1 WHERE key=?", (key,))
        self.db.execute("INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (key, iso(ended_at), final_price,
                         round(final_price / n, 2) if final_price is not None else None,
                         it["shipping"], n, bid_count, method, it["title"], it["url"]))
        self.db.commit()

    def outcomes(self, limit: int = 50):
        return self.db.execute("SELECT * FROM outcomes ORDER BY ended_at DESC LIMIT ?",
                               (limit,)).fetchall()

    def history(self, key: str):
        return self.db.execute("SELECT * FROM observations WHERE key=? ORDER BY ts", (key,)).fetchall()

    def seed_reference(self, refs: list[dict]):
        for r in refs:
            key = f"reference:{r.get('date')}:{r.get('price')}"
            self.db.execute("INSERT OR IGNORE INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (key, r.get("date"), r.get("price"), r.get("price"), r.get("shipping"),
                             1, None, "observed reference", r.get("note", "reference"),
                             r.get("url", "")))
        self.db.commit()

    # ------------------------------------------------------------- alerts
    def last_alert(self, key: str, verdict: str):
        return self.db.execute("SELECT * FROM alerts WHERE key=? AND verdict=? "
                               "ORDER BY ts DESC LIMIT 1", (key, verdict)).fetchone()

    def has_alert_kind(self, key: str, kind: str) -> bool:
        return self.db.execute("SELECT 1 FROM alerts WHERE key=? AND kind=?",
                               (key, kind)).fetchone() is not None

    def record_alert(self, key, kind, verdict, ppm, ts):
        self.db.execute("INSERT INTO alerts VALUES (?,?,?,?,?)", (key, kind, verdict, iso(ts), ppm))
        self.db.commit()

    # ------------------------------------------------------------- source status
    def source_run(self, source, status, detail, n, ts):
        self.db.execute("INSERT OR REPLACE INTO source_runs VALUES (?,?,?,?,?)",
                        (source, iso(ts), status, detail, n))
        self.db.commit()

    def source_runs(self):
        return self.db.execute("SELECT * FROM source_runs ORDER BY source").fetchall()
