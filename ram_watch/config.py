from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MIN_INTERVAL_MIN = 15  # politeness floor; config values below this are raised to it


@dataclass
class Config:
    data_dir: Path
    price_cap_per_module: float = 250.0
    shipping_max_per_module: float = 40.0
    interval_minutes: int = 30
    ending_soon_minutes: int = 60
    final_check_minutes: int = 10
    price_drop_min: float = 1.0
    sources: dict = field(default_factory=dict)
    notify: dict = field(default_factory=dict)
    reference_prices: list = field(default_factory=list)


def load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines); never overrides real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load(path: str | Path) -> Config:
    path = Path(path)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    load_dotenv(path.parent / ".env")
    g = raw.get("general", {})
    data_dir = Path(os.environ.get("RAM_WATCH_DATA", g.get("data_dir", "./data")))
    if not data_dir.is_absolute():
        data_dir = (path.parent / data_dir).resolve()
    p = raw.get("price", {})
    cfg = Config(
        data_dir=data_dir,
        price_cap_per_module=float(p.get("cap_per_module", 250)),
        shipping_max_per_module=float(p.get("shipping_max_per_module", 40)),
        interval_minutes=max(MIN_INTERVAL_MIN, int(g.get("interval_minutes", 30))),
        ending_soon_minutes=int(g.get("ending_soon_minutes", 60)),
        final_check_minutes=int(g.get("final_check_minutes", 10)),
        price_drop_min=float(p.get("price_drop_min", 1.0)),
        sources=raw.get("sources", {}),
        notify=raw.get("notify", {}),
        reference_prices=raw.get("reference", {}).get("sold", []),
    )
    return cfg


def env_or(value: str | None, env_name: str | None) -> str | None:
    """Config values may name an env var instead of holding a secret."""
    if env_name and os.environ.get(env_name):
        return os.environ[env_name]
    return value or None
