from pathlib import Path

import requests

from ram_watch import config as config_mod
from ram_watch.http import PoliteClient, _is_challenge
from protego import Protego


def _resp(status, body, headers=None):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    r.headers.update({"content-type": "text/html", **(headers or {})})
    return r


def test_challenge_detection():
    assert _is_challenge(_resp(403, "x", {"server": "cloudflare", "cf-ray": "1"}))
    assert _is_challenge(_resp(200, "<html><head><title>Just a moment...</title>"))
    assert not _is_challenge(_resp(200, "<html><head><title>DDR4 memory</title><script src=recaptcha.js>"))


def test_robots_wildcards_respected():
    c = PoliteClient()
    origin = "https://pcserverandparts.com"
    c._robots[origin] = Protego.parse("User-agent: *\nDisallow: /search.php\nDisallow: /*?_bc_fsnf=1*\n")
    assert c.allowed(origin + "/components/ram-memory/ddr4/?page=2")
    assert not c.allowed(origin + "/search.php?q=64gb")
    assert not c.allowed(origin + "/components/ram-memory/ddr4/?_bc_fsnf=1&Memory+Size=64GB")


def test_unknown_robots_is_conservative():
    c = PoliteClient()
    c._robots["https://example.com"] = None
    assert not c.allowed("https://example.com/x")


def test_config_interval_floor_and_defaults(tmp_path: Path):
    p = tmp_path / "config.toml"
    p.write_text('[general]\ninterval_minutes = 1\n[price]\n')
    cfg = config_mod.load(p)
    assert cfg.interval_minutes == 15
    assert cfg.price_cap_per_module == 250 and cfg.shipping_max_per_module == 40


def test_repo_config_loads():
    cfg = config_mod.load(Path(__file__).parent.parent / "config.toml")
    assert cfg.shipping_max_per_module == 40.0 and "ebay" in cfg.sources
    assert cfg.reference_prices[0]["price"] == 232.50
