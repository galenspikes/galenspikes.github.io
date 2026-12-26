"""Draw static/preview.png, the picture shown when someone shares a link to the site."""
import shutil
import subprocess
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from . import ROOT

FIREFOX = "/Applications/Firefox.app/Contents/MacOS/firefox"
OUT = ROOT / "static" / "preview.png"


def draw(cfg) -> Path:
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "preview.html"
        page.write_text(env.get_template("preview.html").render(**cfg), encoding="utf-8")
        shutil.copy(ROOT / "static" / "style.css", tmp)
        # Its own empty profile, so a Firefox that's already open is left alone
        subprocess.run([FIREFOX, "--headless", "--no-remote", "--profile", tmp, "--window-size=1200,630",
                        "--screenshot", str(OUT), page.as_uri()], check=True, capture_output=True, timeout=60)
    return OUT
