# ram-watch

A small listing watcher that searches stores for a specific kind of server RAM module and alerts when one is listed under a price cap. The default configuration targets 64GB DDR4 LRDIMMs; the queries, price cap and shipping limit are set in `config.toml`, and the compatibility rules live in `ram_watch/parser.py` and `ram_watch/parts.py`.

**Default target module:** DDR4 **LRDIMM**, **64GB** per module, ECC, **2666 MT/s or faster** (2933 and 3200 also accepted). **4DRx4** is preferred; 2DRx4 LRDIMMs are acceptable but flagged.

| verdict | meaning | alerted? |
|---|---|---|
| `match` | compatible, item price per module ≤ cap, shipping per module ≤ limit (or unknown) | yes |
| `ship-high` | compatible and under the cap, but shipping per module is over the limit | yes, separately; **not** a match |
| `needs-check` | could be compatible but is ambiguous ("R/L", "RDIMM/LRDIMM", "Registered" with no load-reduced marker, no speed, "x4" that may be a lot count or the chip width) | yes, separately; **never** a match |
| `over-cap` / `reject` | too expensive, or not compatible (RDIMM, UDIMM, SODIMM, 3DS/128GB, DDR3/DDR5, 32GB, <2666, for-parts, whole servers) | no (still recorded for the price history) |

## Price rule

- **Cap = item price per module, excluding shipping.** The default is `cap_per_module = 250`. For auctions, the cap applies to the **current bid per module**, not to bid plus shipping.
- **Shipping only matters when it is unreasonable.** If shipping per module is over `shipping_max_per_module` (default **$40**), the listing is marked `ship-high` and alerted on its own. If shipping is unknown, the listing can still match, with a "shipping unknown" note.
- **Lots:** the price and the shipping are both divided by the module count parsed from the title: "lot of 10", "4x64GB", "256GB (4x64GB)", "(4 pcs)", "x4", and "1TB … 16 x 64GB". A bare "x4" or "x8" can mean the chip width rather than a count. If a listing is under the cap only because of such a count, it is downgraded to `needs-check`.
- Shipping is always recorded and shown in alerts, the digest, and the price history.
- **Reference:** `[reference] sold` in `config.toml` seeds known sale prices into the price history as sanity points. The shipped config has one example entry.

## Bidding: deliberately not automated

ram-watch **never bids, and never logs in to or scrapes ebay.com pages.**

- eBay's User Agreement prohibits robots, scrapers and other automated access to its services except through its own APIs.
- The API that can bid (Buy **Offer API**, `placeProxyBid`) is a *Limited Release* API. Only developers approved by eBay business units, under contract, get production access. An ordinary developer keyset can only search.

So every `match` alert carries the direct item link and a recommendation:

1. **Place an eBay max (proxy) bid of $250 per module, plus shipping.** For a lot of N modules that means $250 × N. eBay's own proxy bidding then raises your bid only as far as it needs to.
2. **Or use a sniping service such as Gixen.** It places your max bid a few seconds before the auction ends, using your own eBay account.

## Sources

| adapter | how | default |
|---|---|---|
| `ebay` | official **Buy > Browse API** `item_summary/search` (application token, client-credentials OAuth). Searches FIXED_PRICE, AUCTION and BEST_OFFER listings and reads current bid, bid count, `itemEndDate` and shipping cost. Re-checks with `getItem` 10 min before an auction ends and again after it ends. | enabled; **needs your own API keys** |
| `pcserverandparts` | example store adapter: plain category pages `/components/ram-memory/ddr4/?page=N`. Search and faceted URLs are not used. Reads card `data-name`/`data-product-price` and the spec chips. | **disabled** (example) |
| `atech` | example store adapter: a Shopify predictive-search JSON endpoint `/search/suggest.json`. The store sells **new third-party equivalents**, which are flagged. | **disabled** (example) |
| `jsonld` | generic schema.org `Product` JSON-LD reader for product pages you list in `urls`. It does not crawl or search. | **disabled**, `urls = []` |

The store adapters ship disabled. They show how to add a store; they are not an endorsement that any particular site permits automated access. **Before enabling one, read that site's Terms of Use and only enable it if they allow automated access.** robots.txt compliance alone is not permission.

Politeness rules:

- Every request carries an honest User-Agent: `ram-watch/0.1.0 (personal price watcher; …)`. Setting `notify.contact` adds your contact details to it.
- robots.txt is checked per URL with wildcard support (protego), and any `Crawl-delay` is honoured.
- There is at least 5 s between requests to the same host, and the cycle interval is **at least 15 min**. The config enforces that minimum.
- If a site serves a bot challenge (CAPTCHA, Cloudflare, etc.), the adapter is marked `blocked` for that cycle. There are no proxies, no cookie replay and no header spoofing.
- To switch an adapter off, set `enabled = false` in its `[sources.<name>]` table. A new store means one new file in `ram_watch/adapters/`.

eBay limits:

- The Browse API cannot return **sold or completed** listings; the Marketplace Insights API that can is restricted.
- So for auctions with compatible listings, the outcome is recorded from the last bid seen at the T−10 min re-check, or from `getItem` after the end if eBay still returns the item. Each outcome records which method was used.
- The default 9 queries every 30 min come to about 430 calls a day, well under the default Browse quota of 5,000 calls a day.

## Alerts

Every alert is appended to `data/alerts.jsonl`. After each cycle, `data/digest.md` and `data/digest.html` are rebuilt; they hold the current matches, ship-high and needs-check listings, ended auctions with final price per module, and the status of each source.

The two remote notifiers are optional:

- **Rocket.Chat incoming webhook:** `[notify.webhook] enabled = true` plus env `RAM_WATCH_WEBHOOK_URL`. The payload is Slack-compatible JSON: `text` and `attachments` with `title_link`, colour and fields.
- **ntfy:** `[notify.ntfy] enabled = true` plus `RAM_WATCH_NTFY_URL` (for example `https://ntfy.sh/<secret-topic>`) and an optional `RAM_WATCH_NTFY_TOKEN`.

Dedup and re-alert rules:

- Each item alerts once per verdict.
- It alerts again when its price per module drops by at least `price_drop_min` ($1).
- A matching auction alerts once more when it is **ending within 1 h** while still under the cap.
- Auctions that have already ended never alert.

## Part numbers (checked by web search 2026-10-27)

| part | confirmed | notes |
|---|---|---|
| Micron `MTA72ASS8G72LZ-2G6*` | yes | Micron datasheet (64GB quad-rank LRDIMM, -2G6 = 2666), plus listings for -2G6J2, -2G6B2QG and -2G6D2SG |
| Samsung `M386A8K40BM2-CTD*` | yes | 64GB 4DRx4 PC4-2666V-L |
| Samsung `M386A8K40CM2-CTD*` | yes | 64GB 4Rx4 2666 LRDIMM |
| SK hynix `HMAA8GL7AMR4N-VK*` | yes | 64GB 4DRx4 PC4-2666V-L |
| SK hynix `HMAA8GL7CPR4N-VK*` | yes | 64GB 4Rx4 2666 LRDIMM. One eBay listing mislabels it as an RDIMM. |
| Crucial `CT64G4LFQ4266` | yes | 64GB quad-rank 2666 LRDIMM (discontinued 2020) |
| Crucial `CT64G4LFQ426A` | **no** | No listing found; probably a typo of `CT64G4LFQ4266`. It is still recognised, with the flag `part-variant-not-verified`. |

The parser recognises whole families, so other speed bins are covered too:

- Micron `-2G9` and `-3G2`
- Samsung `-CVF` and `-CWE`
- SK hynix `-WM` and `-XN`. A live example is `HMAA8GL7CPR4N-WM`, a 2933 bin.
- Crucial `CT64G4LFQ4293`

It also rejects related wrong parts by family:

- 32GB `M386A4K40` and `HMA84GL7`
- 128GB 3DS `M386AAG40` and `HMABAGL7`
- RDIMM `M393…` and `HMA…GR7…`
- the 2400-speed `CT64G4LFQ424A`

## Setup (local)

```bash
python -m pip install -e ".[test]"
python -m pytest -q                                  # 72 tests
ram-watch parse "Samsung 64GB 4DRx4 PC4-2666V-L LRDIMM M386A8K40BM2-CTD"
ram-watch once --dry-run                             # live, enabled non-eBay adapters only, nothing sent
ram-watch once --fixtures tests/fixtures             # fully offline, synthetic pages + eBay JSON (enabled adapters only)
ram-watch once                                       # real run (eBay too, if keys are set)
ram-watch loop                                       # forever: every interval + near-end auction checks
```

`--dry-run` keeps its state in `data/dry-run/`, and `--fixtures` keeps its state in `data/fixtures/`, so neither pollutes the real dedup state.

### eBay keys

1. Sign in at <https://developer.ebay.com/> and join the eBay Developers Program (free).
2. Under **Application Keys**, create a **Production** keyset.
   - eBay asks production apps about **Marketplace Account Deletion** notifications. ram-watch stores no eBay user data (it does not store seller names), so choose the option to **opt out / request an exemption**.
3. Copy the **App ID (Client ID)** and the **Cert ID (Client Secret)**. Do not copy the Dev ID.
4. Put them in `.env` next to `config.toml`. `.env` is gitignored; never commit it.
   ```
   EBAY_CLIENT_ID=YourApp-...-PRD-...
   EBAY_CLIENT_SECRET=PRD-...
   ```
5. Optionally, set `ship_to_zip` in `[sources.ebay]` so eBay returns the shipping cost to your address.

Only the public `https://api.ebay.com/oauth/api_scope` application scope is used. There is no user login.

### Rocket.Chat

In Rocket.Chat, go to **Administration → Workspace → Integrations → New → Incoming**, pick the channel, then save. Copy the webhook URL into `RAM_WATCH_WEBHOOK_URL` and set `[notify.webhook] enabled = true`.

## Deploy with Docker

```bash
cp .env.example .env        # then fill in the keys you use
mkdir -p data && sudo chown 10001:10001 data
docker compose up -d --build
docker logs -f ram-watch
```

- `compose.yaml` sets `mem_limit: 512m`, `cpus: 0.5`, `restart: unless-stopped`, and mounts `./data` at `/data`. The image runs as uid 10001.
- To change settings without rebuilding, uncomment the `config.toml` bind mount in `compose.yaml`.
- The digest is written to `data/digest.html`; serve that folder with any static server or open the file directly.

## License

MIT. See `LICENSE`.
