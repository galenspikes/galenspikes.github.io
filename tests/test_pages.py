"""What readers, search engines and link previews get from each page."""
import json
import re
import struct
from html import unescape

import pytest

from portfolio.build import arrange, authors, build, clock, degree, month, new_tabs, pages, shown_jobs


def meta(html, key):
    found = re.findall(rf'<meta (?:name|property)="{key}" content="([^"]+)"', html)
    assert len(found) == 1, f"{key}: {found}"
    return found[0]


@pytest.mark.parametrize("address", ["", "cv.html"])
def test_page_says_what_it_is(site, cfg, address):
    html, base = (site / (address or "index.html")).read_text(), cfg["site"]["base_url"]
    title = re.search(r"<title>(.+?)</title>", html).group(1)
    assert len(title) <= 70 and len(meta(html, "description")) <= 160  # longer is cut off
    assert meta(html, "og:title") == title
    assert meta(html, "og:description") == meta(html, "description")
    assert meta(html, "og:url") == base + address
    assert f'<link rel="canonical" href="{base}{address}" />' in html
    assert len(re.findall(r"<h1[^>]*>", html)) == 1
    assert "noindex" not in html
    picture = site / meta(html, "og:image").removeprefix(base)
    assert struct.unpack(">II", picture.read_bytes()[16:24]) == (1200, 630)


def test_the_sitemap_lists_every_page(site, cfg):
    listed = re.findall(r"<loc>(.+?)</loc>", (site / "sitemap.xml").read_text())
    assert listed == [cfg["site"]["base_url"] + a for a in pages(cfg)]
    assert {p.name for p in site.glob("*.html")} == {a or "index.html" for a in pages(cfg)} | {"404.html"}


def test_the_missing_page_works_at_any_address(site):
    html = (site / "404.html").read_text()
    assert html.index('<base href="/" />') < html.index("href=\"style.css\"")
    assert 'content="noindex"' in html and "canonical" not in html and "og:url" not in html
    assert not re.search(r'href="#', html)


def test_structured_data_says_which_person_this_is(site, cfg):
    raw = re.search(r'<script type="application/ld\+json">(.+?)</script>', (site / "index.html").read_text()).group(1)
    person = json.loads(raw)["mainEntity"]
    assert person["name"] == cfg["person"]["name"] and person["jobTitle"] == "Database Engineer"
    assert f"https://orcid.org/{cfg['person']['orcid']}" in person["sameAs"] and "" not in person["sameAs"]


def test_links_within_the_site_go_somewhere(site):
    for page in site.glob("*.html"):
        html = re.sub(r"<base [^>]*>", "", page.read_text())  # the root the 404 page's links start from, not a link
        for ref in re.findall(r'(?:href|src)="(?!https?:)([^"]+)"', html):
            path, _, part = ref.partition("#")
            target = page if not path else site / path / "index.html" if path.endswith("/") else site / path
            assert target.exists(), ref
            assert not part or f'id="{part}"' in target.read_text(), ref


def test_fetched_text_is_escaped(site):
    html = (site / "index.html").read_text()
    assert "A &lt;title&gt;" in html and "A <title>" not in html


def test_linkedin_replaces_the_orcid_job(con, cfg, tmp_path):
    con.execute("INSERT INTO positions VALUES ('linkedin', 'New Org', 'Engineer', NULL, 'Jan 2020', NULL, 0)")
    build(con, cfg, tmp_path / "docs")
    html = (tmp_path / "docs" / "cv.html").read_text()
    assert "Engineer, New Org" in html and "Jan 2020 to present" in html and "Database Engineer, Org" not in html


def test_a_failed_build_leaves_the_last_one(con, cfg, tmp_path):
    out = tmp_path / "docs"
    build(con, cfg, out)
    before = (out / "index.html").read_text()
    con.execute("DELETE FROM repos")
    with pytest.raises(SystemExit):
        build(con, cfg, out)
    assert (out / "index.html").read_text() == before


def test_the_author_is_always_named():
    assert authors(["A", "B", "C", "D", "E", "Me"], "Me") == {"shown": ["A", "B", "C", "Me"], "others": 2}
    assert authors(["A", "Me"], "Me") == {"shown": ["A", "Me"], "others": 0}


def test_clock():
    assert (clock(414), clock(3725)) == ("6:54", "1:02:05")


def test_galens_own_words_are_used(con, cfg, site):
    html = (site / "index.html").read_text()
    assert cfg["person"]["line"] in html
    assert "Does a thing" in html  # a project without a blurb shows its GitHub description


def test_the_featured_project_comes_first_with_its_name(site, cfg):
    html = (site / "index.html").read_text()
    name = next(p["name"] for p in cfg["projects"] if p.get("featured"))
    assert html.index(f">{name}</a></h2>") < html.index("<h2>Projects</h2>")


def test_project_pictures_are_in_the_site_and_described(site, cfg):
    html = (site / "index.html").read_text()
    tags = re.findall(r"<img\b[^>]*>", html)
    assert len(tags) == sum("picture" in p for p in cfg["projects"])
    for tag in tags:
        src, alt, w, h = re.search(r'src="([^"]+)" alt="([^"]+)" width="(\d+)" height="(\d+)"', tag).groups()
        assert alt and struct.unpack(">II", (site / src).read_bytes()[16:24]) == (int(w), int(h))


def test_job_descriptions_are_left_out(con, cfg, tmp_path):
    con.execute("INSERT INTO positions VALUES ('linkedin', 'O', 'T', '• One     • Two', 'Jan 2020', NULL, 0)")
    build(con, cfg, tmp_path / "docs")
    html = (tmp_path / "docs" / "cv.html").read_text()
    assert "<h3>T, O</h3>" in html and "One" not in html and "•" not in html


def test_cv_only_publications_stay_off_the_front_page(con, cfg, tmp_path):
    for p in cfg["publications"]:
        con.execute("UPDATE publications SET url = ? WHERE doi = ?", (f"https://doi.org/{p['doi']}", p["doi"]))
    build(con, cfg, tmp_path / "docs")
    front, cv = ((tmp_path / "docs" / f).read_text() for f in ("index.html", "cv.html"))
    for p in cfg["publications"]:
        assert p["doi"] in cv and (p["doi"] in front) != p.get("cv_only", False)


def test_education_reads_like_the_jobs(con, cfg, tmp_path):
    con.execute("INSERT INTO education VALUES ('School', 'Bachelor of Science - BS', 'Aug 2010', 'May 2013', 0)")
    build(con, cfg, tmp_path / "docs")
    html = (tmp_path / "docs" / "cv.html").read_text()
    assert "<h3>Bachelor of Science, School</h3>" in html and "Aug 2010 to May 2013" in html
    assert degree("Bachelor of Music") == "Bachelor of Music" and degree(None) is None


def test_skills_lead_and_hide():
    assert arrange(["A", "B", "C", "D"], ["C", "B"], {"A"}) == ["C", "B", "D"]
    assert arrange([], ["C"], {"A"}) == []  # nothing imported yet
    with pytest.raises(SystemExit):
        arrange(["A"], [], {"gone"})


def test_hidden_jobs_are_left_out():
    jobs = [{"title": "T", "organization": "A"}, {"title": "T", "organization": "B"}]
    assert shown_jobs(jobs, {"T, A"}) == jobs[1:]
    assert shown_jobs([], {"T, A"}) == []  # nothing imported yet
    with pytest.raises(SystemExit):
        shown_jobs(jobs, {"gone"})


def test_links_to_other_sites_open_a_new_tab(site):
    assert new_tabs('<a rel="me" href="https://x.org/">x</a>') == '<a rel="me noopener" href="https://x.org/" target="_blank">x</a>'
    for page in site.glob("*.html"):
        for tag in re.findall(r"<a\b[^>]*>", page.read_text()):
            assert ("https://" in tag) == ('target="_blank"' in tag), tag


def test_every_page_has_the_same_navigation(site):
    def nav(name):
        html = (site / name).read_text()
        return re.findall(r">([^<]+)</a>", re.search(r"<nav.*?</nav>", html, re.S).group())
    assert nav("index.html") == nav("cv.html") == nav("404.html") == ["Projects", "Research", "Music / Sound Art", "Writing", "CV"]


@pytest.mark.parametrize("address", ["index.html", "cv.html"])
def test_writing_is_on_the_front_page_and_the_cv(site, cfg, address):
    html = (site / address).read_text()
    for w in cfg["writing"]:
        assert f'href="{w["url"]}"' in html and w["title"] in html and month(w["published"]) in html
        assert w["blurb"] in unescape(html)
