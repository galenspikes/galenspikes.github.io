"""Copy public records into the database. Only public, signed-out addresses are used, so nothing
private can come back. Different sites are fetched at once; one site gets a request at a time."""
import html
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .db import mark_fetched

USER_AGENT = "portfolio-site-builder/0.1"
DELAY = 1.5  # seconds between requests to one site


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def seconds(duration: str | None) -> int:
    """Bandcamp writes durations as P00H08M10S."""
    m = re.fullmatch(r"P(\d+)H(\d+)M(\d+)S", duration or "")
    if not m:
        raise ValueError(f"unexpected duration {duration!r}")
    h, mi, s = map(int, m.groups())
    return h * 3600 + mi * 60 + s


def plain(text: str | None) -> str | None:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip() or None


# --- fetching: each returns plain data and touches no database ---

def github(cfg):
    url = f"https://api.github.com/users/{cfg['person']['github']}/repos?type=owner&per_page=100"
    return url, [r for r in json.loads(get(url)) if not r["private"]]


def orcid(cfg):
    url = f"https://pub.orcid.org/v3.0/{cfg['person']['orcid']}/record"
    return url, json.loads(get(url))


def datacite(cfg):
    """The listed DOIs, and any others registered under the same ORCID iD or name."""
    listed = [p["doi"].lower() for p in cfg["publications"]]
    api = "https://api.datacite.org/dois"
    query = (f'creators.nameIdentifiers.nameIdentifier:"https://orcid.org/{cfg["person"]["orcid"]}"'
             f' OR creators.name:"{cfg["person"]["name"]}"')
    found = json.loads(get(f"{api}?{urllib.parse.urlencode({'query': query, 'page[size]': 100})}"))["data"]
    records = {d["attributes"]["doi"].lower(): d["attributes"] for d in found}
    for doi in listed:
        if doi not in records:
            time.sleep(DELAY)
            records[doi] = json.loads(get(f"{api}/{doi}"))["data"]["attributes"]
    # Figshare registers a second DOI for each version (….v1); the plain one always points to the latest
    others = [d for d in records if d not in listed and not re.search(r"\.v\d+$", d)]
    return api, ({d: records[d] for d in listed}, [(d, records[d]["titles"][0]["title"]) for d in others])


def parse_release(page: str) -> dict:
    d = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))
    tracks = [(t["position"], t["item"]["name"], seconds(t["item"]["duration"]))
              for t in (d.get("track") or {}).get("itemListElement", [])]
    album = d["@type"] == "MusicAlbum"
    return {"title": d["name"], "kind": "album" if album else "track", "published": d.get("datePublished"),
            "description": plain(d.get("description")), "credits": plain(d.get("creditText")),
            "seconds": sum(t[2] for t in tracks) if album else seconds(d["duration"]), "tracks": tracks}


def bandcamp(cfg):
    base = cfg["person"]["bandcamp"]
    listed = [r["url"] for r in cfg["releases"]]
    paths = re.findall(r'href="(/(?:album|track)/[^"?]+)', get(f"{base}/music"))
    releases = {}
    for url in listed:
        time.sleep(DELAY)
        releases[url] = parse_release(get(url))
    return base, (releases, sorted({base + p for p in paths} - set(listed)))


def openalex(cfg):
    """How often each listed DOI has been cited."""
    dois = "|".join(p["doi"].lower() for p in cfg["publications"])
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(
        {"filter": f"doi:{dois}", "select": "doi,cited_by_count", "per-page": 100})
    return url, {w["doi"].removeprefix("https://doi.org/"): w["cited_by_count"] for w in json.loads(get(url))["results"]}


def apple(cfg):
    url = f"https://itunes.apple.com/lookup?id={cfg['person']['apple_artist_id']}&entity=album&limit=200"
    return url, [r for r in json.loads(get(url))["results"] if r["wrapperType"] == "collection"]


# --- saving ---

def save_github(con, repos):
    con.execute("DELETE FROM repos")
    con.executemany("INSERT INTO repos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (r["name"], r["html_url"], r["description"], r["language"], r["homepage"] or None,
         (r["license"] or {}).get("spdx_id"), r["fork"], r["archived"], r["pushed_at"]) for r in repos])


def save_orcid(con, record):
    groups = record["activities-summary"]["employments"]["affiliation-group"]
    jobs = [s["employment-summary"] for g in groups for s in g["summaries"]]
    year = lambda d: d["year"]["value"] if d and d.get("year") else None
    con.execute("DELETE FROM positions WHERE source = 'orcid'")
    con.executemany("INSERT INTO positions VALUES ('orcid', ?, ?, NULL, ?, ?, ?)", [
        (j["organization"]["name"], j["role-title"], year(j["start-date"]), year(j["end-date"]), i)
        for i, j in enumerate(jobs) if j["role-title"]])


def save_datacite(con, records):
    con.execute("DELETE FROM publications")
    for doi, a in records.items():
        issued = next((d["date"] for d in a["dates"] if d["dateType"] == "Issued"), str(a["publicationYear"]))
        kind = a["types"].get("resourceType") or a["types"]["resourceTypeGeneral"]
        abstract = next((d["description"] for d in a["descriptions"] if d["descriptionType"] == "Abstract"), None)
        rights = next((r.get("rightsIdentifier") for r in a["rightsList"]), None)
        con.execute("INSERT INTO publications VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (doi, plain(a["titles"][0]["title"]), kind, issued, a["publisher"],
                     f"https://doi.org/{doi}", plain(abstract), rights))
        for i, c in enumerate(a["creators"], 1):
            iri = next((n["nameIdentifier"] for n in c.get("nameIdentifiers", [])
                        if n["nameIdentifierScheme"] == "ORCID"), None)
            con.execute("INSERT INTO publication_authors VALUES (?, ?, ?, ?)", (doi, i, c["name"], iri))


def save_bandcamp(con, releases):
    con.execute("DELETE FROM releases")
    for url, r in releases.items():
        con.execute("INSERT INTO releases VALUES (?, ?, ?, ?, ?, ?, ?)", (
            url, r["title"], r["kind"], r["published"], r["description"], r["credits"], r["seconds"]))
        con.executemany("INSERT INTO release_tracks VALUES (?, ?, ?, ?)", [(url, *t) for t in r["tracks"]])


def save_openalex(con, counts):
    con.execute("DELETE FROM citations")
    con.executemany("INSERT INTO citations VALUES (?, ?)", counts.items())


def save_apple(con, albums):
    con.execute("DELETE FROM apple_albums")
    con.executemany("INSERT INTO apple_albums VALUES (?, ?, ?, ?, ?)", [
        (a["collectionId"], a["collectionName"], a["collectionViewUrl"].split("?")[0],
         a["releaseDate"][:10], a["trackCount"]) for a in albums])


def refresh(con, cfg) -> None:
    """Fetch everything first and save only if it all arrived, so a bad connection changes nothing."""
    with ThreadPoolExecutor() as pool:
        jobs = {f.__name__: pool.submit(f, cfg) for f in (github, orcid, datacite, bandcamp, openalex, apple)}
        got = {name: job.result() for name, job in jobs.items()}
    repos, record = got["github"][1], got["orcid"][1]
    (records, other_dois), (releases, other_releases) = got["datacite"][1], got["bandcamp"][1]
    with con:
        save_github(con, repos)
        save_orcid(con, record)
        save_datacite(con, records)
        save_bandcamp(con, releases)
        save_openalex(con, got["openalex"][1])
        save_apple(con, got["apple"][1])
        for name, (url, _) in got.items():
            mark_fetched(con, name, url)
    print(f"{len(repos)} repositories, {len(records)} publications, {len(releases)} releases")
    listed = {p["repo"] for p in cfg["projects"]}
    unlisted = [("repository", r["name"]) for r in repos if r["name"] not in listed and not r["fork"]]
    unlisted += [("publication", f"{d}  {t}") for d, t in other_dois] + [("release", u) for u in other_releases]
    on_site = {r.get("apple_id") for r in cfg["releases"]}
    unlisted += [("Apple Music", f"{a['collectionId']}  {a['collectionName']}")
                 for a in got["apple"][1] if a["collectionId"] not in on_site]
    if unlisted:
        print("\nPublic, but not on the site (add to content/site.toml to show):")
        for kind, what in unlisted:
            print(f"  {kind:12} {what}")
