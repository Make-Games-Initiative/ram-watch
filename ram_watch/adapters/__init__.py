from .atech import ATech
from .ebay import EbayBrowse
from .jsonld import JsonLdProducts
from .pcserverandparts import PcServerAndParts

REGISTRY = {cls.name: cls for cls in (EbayBrowse, PcServerAndParts, ATech, JsonLdProducts)}


def build(sources_conf: dict) -> list:
    """Instantiate adapters for every [sources.<name>] table (enabled=false disables)."""
    out = []
    for name, conf in sources_conf.items():
        cls = REGISTRY.get(name)
        if cls is None:
            raise ValueError(f"unknown source '{name}' (known: {', '.join(REGISTRY)})")
        out.append(cls(conf))
    return out
