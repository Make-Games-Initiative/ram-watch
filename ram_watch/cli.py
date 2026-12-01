from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__
from . import config as config_mod
from .parser import parse_title
from .runner import build_all, loop, run_cycle


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ram-watch", description="Watch listings for compatible DDR4 64GB LRDIMMs.")
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("once", "loop"):
        p = sub.add_parser(name, help="run one cycle" if name == "once" else "run forever")
        p.add_argument("--dry-run", action="store_true",
                       help="skip eBay; webhook/ntfy only logged; state kept in <data>/dry-run/ (<data>/fixtures/ with --fixtures)")
        if name == "once":
            p.add_argument("--fixtures", type=Path, help="parse saved pages from this dir instead of the network")
    p = sub.add_parser("parse", help="classify one title (debug)")
    p.add_argument("title")
    p.add_argument("--extra", default="")
    sub.add_parser("digest", help="print the markdown digest")
    a = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if a.cmd == "parse":
        c = parse_title(a.title, a.extra)
        print(json.dumps(c.__dict__, indent=2))
        return 0

    cfg = config_mod.load(a.config)
    if getattr(a, "fixtures", None):
        cfg.data_dir = cfg.data_dir / "fixtures"
    elif getattr(a, "dry_run", False):
        cfg.data_dir = cfg.data_dir / "dry-run"
    store, ads, nts = build_all(cfg)
    if a.cmd == "digest":
        from .digest import render
        print(render(store, cfg, "now")[0])
        return 0
    if a.cmd == "once":
        alerts = run_cycle(cfg, store, ads, nts, dry_run=a.dry_run, fixtures=a.fixtures)
        for al in alerts:
            print(al.text(), end="\n\n")
        print(f"{len(alerts)} alert(s). Digest: {cfg.data_dir / 'digest.html'}")
        for s in store.source_runs():
            print(f"  {s['source']:<18} {s['status']:<9} items={s['n']:<4} {s['detail'] or ''}")
        store.close()
        return 0
    loop(cfg, store, ads, nts, dry_run=a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
