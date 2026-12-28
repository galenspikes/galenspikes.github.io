"""Render the database and content/site.toml into docs/, which GitHub Pages serves."""
import re
import shutil
import struct
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from . import ROOT
from .db import rows

OUT = ROOT / "docs"
HIDDEN_SKILLS = ROOT / "data" / "private" / "hidden-skills.txt"
HIDDEN_JOBS = ROOT / "data" / "private" / "hidden-jobs.txt"
SHOWN_AUTHORS = 4


def clock(s: int) -> str:
    h, rest = divmod(s, 3600)
    return f"{h}:{rest // 60:02}:{rest % 60:02}" if h else f"{rest // 60}:{rest % 60:02}"


def month(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%B %Y") if len(iso) == 10 else iso


def authors(names: list[str], me: str) -> dict:
    """The first few authors, always including me, and how many are left out."""
    shown = names[:SHOWN_AUTHORS]
    if me not in shown:
        shown = [*names[:SHOWN_AUTHORS - 1], me]
    return {"shown": shown, "others": len(names) - len(shown)}


def hidden(path: Path) -> set[str]:
    if not path.exists():
        return set()
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return {line for line in lines if line and not line.startswith("#")}


def arrange(skills: list[str], lead: list[str], hidden: set[str]) -> list[str]:
    """The lead skills first, then the rest in their own order, without the hidden ones."""
    unknown = (set(lead) | hidden) - set(skills)
    if skills and unknown:  # a renamed skill must not quietly reappear or drop out of the lead
        raise SystemExit(f"Not among the LinkedIn skills: {', '.join(sorted(unknown))}")
    first = [s for s in lead if s in skills]
    return [s for s in [*first, *(s for s in skills if s not in first)] if s not in hidden]


def shown_jobs(jobs: list[dict], hidden: set[str]) -> list[dict]:
    """The jobs without the hidden ones, which are named "Title, Organization"."""
    names = [f"{j['title']}, {j['organization']}" for j in jobs]
    unknown = hidden - set(names)
    if jobs and unknown:  # a renamed job must not quietly reappear
        raise SystemExit(f"Not among the LinkedIn jobs: {'; '.join(sorted(unknown))}")
    return [j for j, name in zip(jobs, names) if name not in hidden]


def new_tabs(html: str) -> str:
    """Links to other sites open in a new tab. Links within this one are relative, so any full address is another site
    (Capricorn's included, though it shares the domain)."""
    def edit(m: re.Match) -> str:
        tag = m.group()
        rel = re.search(r' rel="([^"]*)"', tag)
        tag = tag.replace(rel.group(), f' rel="{rel.group(1)} noopener"') if rel else tag[:-1] + ' rel="noopener">'
        return tag[:-1] + ' target="_blank">'
    return re.sub(r'<a\b[^>]*\bhref="https?://[^>]*>', edit, html)


def degree(name: str | None) -> str | None:
    """LinkedIn adds the abbreviation to some degrees: "Bachelor of Science - BS"."""
    return re.sub(r" - [A-Z][A-Za-z.]{1,5}$", "", name) if name else name


def png_size(path: Path) -> tuple[int, int]:
    """Width and height, so the page keeps the space while the picture loads."""
    return struct.unpack(">II", path.read_bytes()[16:24])


def one(con, sql: str, key: str) -> dict:
    found = rows(con, sql, key)
    if not found:
        raise SystemExit(f"{key} is in content/site.toml but not in the database: run make refresh")
    return found[0]


def context(con, cfg) -> dict:
    me = cfg["person"]["name"]
    projects = []
    for p in cfg["projects"]:
        repo = one(con, "SELECT * FROM repos WHERE name = ?", p["repo"])
        if not (p.get("blurb") or repo["description"]):
            raise SystemExit(f"{p['repo']} has no GitHub description: write one there, or a blurb in content/site.toml")
        projects.append({"featured": False, "blurb": repo["description"], **repo, **p})
        if "picture" in p:
            projects[-1]["picture_size"] = png_size(ROOT / "static" / p["picture"])
    pubs = []
    cited = {r["doi"]: r["cited_by"] for r in rows(con, "SELECT * FROM citations")}
    for p in cfg["publications"]:
        row = one(con, "SELECT * FROM publications WHERE doi = ?", p["doi"].lower())
        names = [a["name"] for a in rows(
            con, "SELECT name FROM publication_authors WHERE doi = ? ORDER BY position", row["doi"])]
        pubs.append({"note": None, "cv_only": False, **row, **p, "when": month(row["issued"]), "cited_by": cited.get(row["doi"], 0),
                     "authors": authors(names, me)})
    pubs.sort(key=lambda p: p["issued"], reverse=True)
    releases = []
    for r in cfg["releases"]:
        row = one(con, "SELECT * FROM releases WHERE url = ?", r["url"])
        tracks = rows(con, "SELECT title, seconds FROM release_tracks WHERE url = ? ORDER BY position", r["url"])
        apple = one(con, "SELECT url FROM apple_albums WHERE id = ?", r["apple_id"])["url"] if "apple_id" in r else None
        releases.append({"apple_music": apple, "note": row["description"], **row, **r, "length": clock(row["seconds"]), "minutes": round(row["seconds"] / 60),
                         "tracks": [{**t, "length": clock(t["seconds"])} for t in tracks]})
    # LinkedIn has dates, so it replaces the ORCID entry once imported
    jobs = (shown_jobs(rows(con, "SELECT * FROM positions WHERE source = 'linkedin' ORDER BY sort_order"), hidden(HIDDEN_JOBS))
            or rows(con, "SELECT * FROM positions WHERE source = 'orcid' ORDER BY sort_order"))
    writing = [{"blurb": None, **w, "when": month(w["published"])} for w in cfg.get("writing", [])]
    return {
        **cfg, "projects": projects, "publications": pubs, "releases": releases, "writing": writing, "positions": jobs,
        "education": [{**e, "degree": degree(e["degree"])} for e in rows(con, "SELECT * FROM education ORDER BY sort_order")],
        "skills": arrange([s["name"] for s in rows(con, "SELECT name FROM skills ORDER BY sort_order")],
                          cfg["cv"]["lead_skills"], hidden(HIDDEN_SKILLS)),
        "certifications": rows(con, "SELECT * FROM certifications ORDER BY sort_order"),
        "structured": structured(cfg, jobs),
    }


def profiles(person: dict) -> list[str]:
    return [person["linkedin"], f"https://github.com/{person['github']}",
             f"https://orcid.org/{person['orcid']}", person["bandcamp"], person["apple_music"]]


def structured(cfg, jobs) -> dict:
    """schema.org data: tells search engines which Galen Spikes this is."""
    person = {
        "@type": "Person", "name": cfg["person"]["name"], "url": cfg["site"]["base_url"],
        "description": cfg["person"]["line"], "sameAs": profiles(cfg["person"]),
    }
    current = next((j for j in jobs if not j["finished"]), None)
    if current:
        person["jobTitle"] = current["title"]
        person["worksFor"] = {"@type": "Organization", "name": current["organization"]}
    return {"@context": "https://schema.org", "@type": "ProfilePage", "url": cfg["site"]["base_url"],
            "mainEntity": person}


def pages(cfg) -> dict[str, dict]:
    """Address -> template, title and description. The sitemap lists exactly these."""
    name = cfg["person"]["name"]
    return {
        "": {"template": "index.html", "title": cfg["site"]["title"], "description": cfg["person"]["line"]},
        "cv.html": {"template": "cv.html", "title": f"{name} - CV",
                    "description": f"CV of {name}: {cfg['person']['line']}"},
    }


def build(con, cfg, out: Path = OUT) -> list[Path]:
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True,
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    ctx = context(con, cfg)
    base = cfg["site"]["base_url"]
    files = {}
    for address, page in pages(cfg).items():
        files[address or "index.html"] = new_tabs(env.get_template(page["template"]).render(
            **ctx, page={**page, "url": base + address}))
    # GitHub shows this at any address that doesn't exist, however deep, so its links start from the site's root
    files["404.html"] = new_tabs(env.get_template("404.html").render(**ctx, page={
        "title": f"Page not found - {cfg['person']['name']}", "description": "Page not found",
        "root": urlparse(base).path}))
    urls = "".join(f"  <url><loc>{base}{a}</loc></url>\n" for a in pages(cfg))
    files["sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n')
    files["robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {base}sitemap.xml\n"
    files[".nojekyll"] = ""
    host = urlparse(base).hostname
    if not host.endswith(".github.io"):
        files["CNAME"] = host + "\n"
    # All of docs/ is generated, so start clean; nothing is removed unless the pages above rendered
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "static", out, ignore=shutil.ignore_patterns(".DS_Store"))
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    return sorted(p for p in out.rglob("*") if p.is_file())
