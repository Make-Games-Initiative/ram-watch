"""Pluggable notifiers.  Every alert goes to alerts.jsonl; webhook (Rocket.Chat
incoming-webhook / Slack-compatible JSON) and ntfy are optional.

ram-watch NEVER bids.  Alerts carry the item link and a manual-bid recommendation.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

import requests

from . import USER_AGENT
from .config import env_or

log = logging.getLogger(__name__)

COLORS = {"match": "#2e7d32", "needs-check": "#f9a825", "ship-high": "#ef6c00"}
LABEL = {"match": "MATCH", "needs-check": "NEEDS-CHECK", "ship-high": "SHIP-HIGH"}


@dataclass
class Alert:
    key: str
    kind: str                  # new / price-drop / ending-soon
    verdict: str               # match / needs-check / ship-high
    title: str
    url: str
    source: str
    price_per_module: float | None
    shipping_per_module: float | None
    module_count: int
    total_price: float | None
    shipping_total: float | None
    buying_options: list[str]
    end_time: str | None
    bid_count: int | None
    flags: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cap: float = 250.0
    ts: str = ""

    @property
    def recommendation(self) -> str:
        if self.verdict == "ship-high":
            return ("Item price is under the cap but shipping is above the per-module limit: "
                    "ask the seller for cheaper shipping, or decide by hand. Not counted as a match.")
        if self.verdict != "match":
            return "Check the listing by hand (module label photo / part number) before buying."
        n = self.module_count
        tot = f" (= ${self.cap * n:,.2f} for {n} modules)" if n > 1 else ""
        if "AUCTION" in self.buying_options:
            return (f"Place an eBay max (proxy) bid of ${self.cap:,.2f}/module{tot}, plus shipping, "
                    f"or schedule it on a sniping service such as Gixen. ram-watch never bids.")
        return "Fixed price under the cap: buy manually via the link if it checks out."

    def headline(self) -> str:
        ppm = f"${self.price_per_module:,.2f}/module" if self.price_per_module is not None else "price ?"
        ship = ("ship ?" if self.shipping_per_module is None
                else f"ship ${self.shipping_per_module:,.2f}/module")
        lot = f" x{self.module_count}" if self.module_count > 1 else ""
        kind = {"new": "", "price-drop": " PRICE DROP", "ending-soon": " ENDING <1h"}.get(self.kind, "")
        return f"[{LABEL.get(self.verdict, self.verdict)}{kind}] {ppm}{lot}, {ship} | {self.source}"

    def text(self) -> str:
        lines = [self.headline(), self.title, self.url]
        if "AUCTION" in self.buying_options:
            lines.append(f"Auction: current bid ${self.total_price or 0:,.2f}, "
                         f"{self.bid_count or 0} bids, ends {self.end_time}")
        if self.flags:
            lines.append("Flags: " + ", ".join(self.flags))
        if self.reasons:
            lines.append("Why check: " + ", ".join(self.reasons))
        if self.notes:
            lines.append("Notes: " + ", ".join(self.notes))
        lines.append(self.recommendation)
        return "\n".join(lines)


class JsonlNotifier:
    name = "jsonl"

    def __init__(self, data_dir: Path):
        self.path = data_dir / "alerts.jsonl"

    def send(self, a: Alert, dry_run: bool = False) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            d = asdict(a)
            d["recommendation"] = a.recommendation
            f.write(json.dumps(d) + "\n")


def rocketchat_payload(a: Alert) -> dict:
    """Rocket.Chat incoming-webhook body (also accepted by Slack/Mattermost)."""
    fields = [{"short": True, "title": "Per module", "value":
               f"${a.price_per_module:,.2f}" if a.price_per_module is not None else "?"},
              {"short": True, "title": "Shipping/module", "value":
               "?" if a.shipping_per_module is None else f"${a.shipping_per_module:,.2f}"},
              {"short": True, "title": "Modules", "value": str(a.module_count)},
              {"short": True, "title": "Source", "value": a.source}]
    if "AUCTION" in a.buying_options:
        fields.append({"short": False, "title": "Auction",
                       "value": f"bid ${a.total_price or 0:,.2f}, {a.bid_count or 0} bids, ends {a.end_time}"})
    if a.flags or a.reasons or a.notes:
        fields.append({"short": False, "title": "Flags",
                       "value": ", ".join(a.flags + a.reasons + a.notes)})
    return {
        "alias": "ram-watch",
        "text": a.headline(),
        "attachments": [{"title": a.title[:250], "title_link": a.url, "color": COLORS.get(a.verdict),
                         "text": a.recommendation, "fields": fields}],
    }


class WebhookNotifier:
    name = "webhook"

    def __init__(self, conf: dict):
        self.url = env_or(conf.get("url"), conf.get("url_env", "RAM_WATCH_WEBHOOK_URL"))

    def send(self, a: Alert, dry_run: bool = False) -> None:
        body = rocketchat_payload(a)
        if dry_run or not self.url:
            log.info("[webhook%s] %s", " dry-run" if dry_run else " (no url)", json.dumps(body)[:300])
            return
        r = requests.post(self.url, json=body, timeout=20, headers={"User-Agent": USER_AGENT})
        if r.status_code >= 300:
            log.warning("webhook HTTP %s: %s", r.status_code, r.text[:200])


class NtfyNotifier:
    name = "ntfy"

    def __init__(self, conf: dict):
        self.url = env_or(conf.get("topic_url"), conf.get("topic_url_env", "RAM_WATCH_NTFY_URL"))
        self.token = env_or(None, conf.get("token_env", "RAM_WATCH_NTFY_TOKEN"))

    def send(self, a: Alert, dry_run: bool = False) -> None:
        if dry_run or not self.url:
            log.info("[ntfy%s] %s", " dry-run" if dry_run else " (no url)", a.headline())
            return
        h = {"Title": a.headline().encode("utf-8"), "Click": a.url,
             "Tags": {"match": "moneybag", "needs-check": "mag", "ship-high": "truck"}.get(a.verdict, ""),
             "Priority": "high" if a.verdict == "match" else "default", "User-Agent": USER_AGENT}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        r = requests.post(self.url, data=a.text().encode("utf-8"), headers=h, timeout=20)
        if r.status_code >= 300:
            log.warning("ntfy HTTP %s: %s", r.status_code, r.text[:200])


def build(conf: dict, data_dir: Path) -> list:
    out = [JsonlNotifier(data_dir)]
    if conf.get("webhook", {}).get("enabled"):
        out.append(WebhookNotifier(conf["webhook"]))
    if conf.get("ntfy", {}).get("enabled"):
        out.append(NtfyNotifier(conf["ntfy"]))
    return out
