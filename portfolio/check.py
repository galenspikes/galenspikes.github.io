"""Stop personal information reaching the public repository.

Looks at every file git would publish (tracked, or new and not ignored), docs/ included. Your own
private terms go in data/private/terms.txt, one per line, which git ignores.
"""
import re
import subprocess
from pathlib import Path

from . import ROOT

TERMS = ROOT / "data" / "private" / "terms.txt"
ALLOWED_EMAILS = re.compile(r"@(example\.(com|org)|users\.noreply\.github\.com)$", re.I)
BINARY_OK = {".png", ".jpg", ".ico", ".woff2"}
NEVER = re.compile(r"(^data/|^\.claude/|\.(db|sqlite3?|zip|csv|docx?|pages|env)$|(^|/)\.env)", re.I)
PATTERNS = {
    "email address": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I),
    "phone number": re.compile(r"(?<![\w./-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])"),
    "street address": re.compile(
        r"\b\d{1,5} (?:[NSEW]\.? )?(?:[A-Z][a-z]+ ){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|"
        r"Boulevard|Blvd|Court|Ct|Circle|Way|Place|Pl)\b"),
    "social security number": re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])"),
    "secret key": re.compile(r"\b(?:gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[A-Z0-9]{16})\b|-----BEGIN [A-Z ]*PRIVATE KEY"),
    "path on this computer": re.compile(r"/(?:Users|home)/\w+"),
}
# Loading anything from another site would tell that site who is visiting
REMOTE = re.compile(r"""<(?:script|img|iframe|audio|video|source)\b[^>]*\ssrc=["']?(?:https?:)?//"""
                    r"""|<link\b[^>]*rel="(?:stylesheet|preload|preconnect|icon)"[^>]*href="(?:https?:)?//"""
                    r"""|url\(["']?(?:https?:)?//|@import""", re.I)


def problems(name: str, text: str, terms: list[str] = ()) -> list[tuple[int, str]]:
    """(line, what) for each problem. Never the matched text itself, so output is safe to paste."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for what, pattern in PATTERNS.items():
            hits = [m.group() for m in pattern.finditer(line)]
            if what == "email address":
                hits = [h for h in hits if not ALLOWED_EMAILS.search(h)]
            if hits:
                found.append((n, what))
        if any(t.casefold() in line.casefold() for t in terms):
            found.append((n, "a term from data/private/terms.txt"))
        if name.startswith(("docs/", "static/", "templates/")) and REMOTE.search(line):
            found.append((n, "loads something from another site"))
    return found


def public_files(root: Path = ROOT) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    return [f for f in out.split("\0") if f and (root / f).is_file()]


def main() -> int:
    terms = []
    if TERMS.exists():
        lines = (line.strip() for line in TERMS.read_text(encoding="utf-8").splitlines())
        terms = [line for line in lines if line and not line.startswith("#")]
    files, bad = public_files(), 0
    for name in files:
        if NEVER.search(name):
            print(f"{name}: this kind of file is never published")
            bad += 1
            continue
        if Path(name).suffix.lower() in BINARY_OK:
            continue
        for line, what in problems(name, (ROOT / name).read_text(encoding="utf-8"), terms):
            print(f"{name}:{line}: {what}")
            bad += 1
    print(f"{len(files)} public files checked, {bad} problem{'s' * (bad != 1)}")
    if not terms:
        print("No private terms listed: add your phone, street and so on to data/private/terms.txt")
    return 1 if bad else 0
