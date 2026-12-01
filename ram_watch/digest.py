"""Tiny static digest (Markdown + HTML) regenerated after every cycle."""
from __future__ import annotations

import html
import json
from pathlib import Path

SECTIONS = [("match", "Matches (≤ cap per module, shipping OK)"),
            ("ship-high", "Under cap but shipping too high"),
            ("needs-check", "Needs a manual check (RDIMM/LRDIMM ambiguous, speed missing, …)")]


def _money(v):
    return "?" if v is None else f"${v:,.2f}"


def _rows(store, verdict):
    return store.items("verdict=? AND ended=0 AND available=1", (verdict,))


def render(store, cfg, generated_at: str) -> tuple[str, str]:
    md = [f"# ram-watch digest", "",
          f"Generated {generated_at} · cap {_money(cfg.price_cap_per_module)}/module (excl. shipping) · "
          f"shipping max {_money(cfg.shipping_max_per_module)}/module", ""]
    hs = [f"<h1>ram-watch digest</h1><p class=meta>Generated {html.escape(generated_at)} · cap "
          f"{_money(cfg.price_cap_per_module)}/module (excl. shipping) · shipping max "
          f"{_money(cfg.shipping_max_per_module)}/module</p>"]
    for verdict, heading in SECTIONS:
        rows = _rows(store, verdict)
        md += [f"## {heading} ({len(rows)})", ""]
        hs.append(f"<h2 class={verdict}>{html.escape(heading)} ({len(rows)})</h2>")
        if not rows:
            md += ["_none_", ""]
            hs.append("<p class=none>none</p>")
            continue
        md += ["| $/module | ship/module | n | type | ends | flags | title |", "|---|---|---|---|---|---|---|"]
        hs.append("<table><tr><th>$/module</th><th>ship/module</th><th>n</th><th>type</th>"
                  "<th>ends</th><th>flags</th><th>title</th></tr>")
        for r in rows:
            buying = "/".join(json.loads(r["buying"] or "[]"))
            flags = ", ".join(json.loads(r["flags"] or "[]") + json.loads(r["reasons"] or "[]")
                              + json.loads(r["notes"] or "[]"))
            md.append(f"| {_money(r['ppm'])} | {_money(r['spm'])} | {r['module_count']} | {buying} | "
                      f"{r['end_time'] or ''} | {flags} | [{r['title'].replace('|', '/')}]({r['url']}) |")
            hs.append(f"<tr><td>{_money(r['ppm'])}</td><td>{_money(r['spm'])}</td><td>{r['module_count']}</td>"
                      f"<td>{html.escape(buying)}</td><td>{html.escape(r['end_time'] or '')}</td>"
                      f"<td>{html.escape(flags)}</td><td><a href=\"{html.escape(r['url'])}\">"
                      f"{html.escape(r['title'])}</a></td></tr>")
        md.append("")
        hs.append("</table>")

    outs = store.outcomes(30)
    md += ["## Ended auctions / price history", "",
           "| ended | final $/module | ship | bids | how | title |", "|---|---|---|---|---|---|"]
    hs.append("<h2>Ended auctions / price history</h2><table><tr><th>ended</th><th>final $/module</th>"
              "<th>ship</th><th>bids</th><th>how</th><th>title</th></tr>")
    for o in outs:
        md.append(f"| {o['ended_at']} | {_money(o['final_ppm'])} | {_money(o['shipping'])} | "
                  f"{o['bid_count'] if o['bid_count'] is not None else ''} | {o['method']} | {o['title']} |")
        hs.append(f"<tr><td>{html.escape(str(o['ended_at']))}</td><td>{_money(o['final_ppm'])}</td>"
                  f"<td>{_money(o['shipping'])}</td><td>{o['bid_count'] if o['bid_count'] is not None else ''}"
                  f"</td><td>{html.escape(o['method'])}</td><td>{html.escape(o['title'] or '')}</td></tr>")
    md.append("")
    hs.append("</table>")

    md += ["## Sources (last run)", "", "| source | when | status | items | detail |", "|---|---|---|---|---|"]
    hs.append("<h2>Sources (last run)</h2><table><tr><th>source</th><th>when</th><th>status</th>"
              "<th>items</th><th>detail</th></tr>")
    for s in store.source_runs():
        md.append(f"| {s['source']} | {s['ts']} | {s['status']} | {s['n']} | {s['detail'] or ''} |")
        hs.append(f"<tr><td>{s['source']}</td><td>{s['ts']}</td><td class={s['status']}>{s['status']}</td>"
                  f"<td>{s['n']}</td><td>{html.escape(s['detail'] or '')}</td></tr>")
    md += ["", "ram-watch never bids. For auctions, place an eBay max bid of the cap per module "
           "(plus shipping) yourself, or use a sniping service such as Gixen.", ""]
    hs.append("<p class=foot>ram-watch never bids. For auctions, place an eBay max bid of the cap per "
              "module (plus shipping) yourself, or use a sniping service such as Gixen.</p>")

    page = ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'><title>ram-watch digest</title>"
            "<style>:root{--bg:#fff;--fg:#1a1a1a;--mut:#666;--line:#ddd}"
            "@media (prefers-color-scheme:dark){:root{--bg:#141414;--fg:#e8e8e8;--mut:#999;--line:#333}}"
            "body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:16px;max-width:1200px}"
            "table{border-collapse:collapse;width:100%;display:block;overflow-x:auto}"
            "td,th{border-bottom:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}"
            ".meta,.none,.foot{color:var(--mut)}h2.match{color:#2e7d32}h2.ship-high{color:#ef6c00}"
            "h2.needs-check{color:#b8860b}a{color:inherit}</style></head><body>"
            + "".join(hs) + "</body></html>")
    return "\n".join(md), page


def write(store, cfg, generated_at: str) -> tuple[Path, Path]:
    md, page = render(store, cfg, generated_at)
    pm, ph = cfg.data_dir / "digest.md", cfg.data_dir / "digest.html"
    pm.write_text(md, encoding="utf-8")
    ph.write_text(page, encoding="utf-8")
    return pm, ph
