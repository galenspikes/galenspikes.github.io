"""A made-up database, so the tests need no network and none of the real data."""
import pytest

from portfolio import build as builder, config, db
from portfolio.build import build


@pytest.fixture(autouse=True)
def no_private_lists(monkeypatch, tmp_path):
    monkeypatch.setattr(builder, "HIDDEN_SKILLS", tmp_path / "none")
    monkeypatch.setattr(builder, "HIDDEN_JOBS", tmp_path / "none")


@pytest.fixture
def cfg():
    return config.load()


@pytest.fixture
def con(cfg):
    con = db.connect(":memory:")
    for p in cfg["projects"]:
        con.execute("INSERT INTO repos VALUES (?, 'https://github.com/x/y', 'Does a thing', 'Python', NULL, 'MIT', 0, 0, '')", (p["repo"],))
    for p in cfg["publications"]:
        con.execute("INSERT INTO publications VALUES (?, 'A <title>', 'Poster', '2026-10-28', 'P', 'https://doi.org/x', '', '')", (p["doi"],))
        for i, name in enumerate(["A", "B", "C", "D", "E", cfg["person"]["name"]], 1):
            con.execute("INSERT INTO publication_authors VALUES (?, ?, ?, NULL)", (p["doi"], i, name))
    for r in cfg["releases"]:
        con.execute("INSERT INTO releases VALUES (?, 'R', 'track', NULL, NULL, NULL, 1604)", (r["url"],))
        if "apple_id" in r:
            con.execute("INSERT INTO apple_albums VALUES (?, 'R', 'https://music.apple.com/x', '2024-01-01', 1)", (r["apple_id"],))
    con.execute("INSERT INTO positions VALUES ('orcid', 'Org', 'Database Engineer', NULL, NULL, NULL, 0)")
    db.mark_fetched(con, "test", "test")
    return con


@pytest.fixture
def site(con, cfg, tmp_path):
    build(con, cfg, tmp_path / "docs")
    return tmp_path / "docs"
