"""content/site.toml: what the site says, and the list of what it may show."""
import tomllib

from . import ROOT

CONTENT = ROOT / "content" / "site.toml"


def load() -> dict:
    return tomllib.loads(CONTENT.read_text(encoding="utf-8"))
