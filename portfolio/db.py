"""The local database. It is never committed; docs/ is what the public sees."""
import sqlite3
from pathlib import Path

from . import ROOT

DB_PATH = ROOT / "data" / "site.db"

# There is deliberately no column for an email, phone number, street address or birth date.
SCHEMA = """
CREATE TABLE IF NOT EXISTS fetches (
    source TEXT PRIMARY KEY, url TEXT NOT NULL, fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS repos (
    name TEXT PRIMARY KEY, url TEXT NOT NULL, description TEXT, language TEXT, homepage TEXT,
    license TEXT, is_fork INTEGER NOT NULL, is_archived INTEGER NOT NULL, pushed_at TEXT
);
CREATE TABLE IF NOT EXISTS publications (
    doi TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, issued TEXT NOT NULL,
    publisher TEXT, url TEXT NOT NULL, abstract TEXT, license TEXT
);
CREATE TABLE IF NOT EXISTS publication_authors (
    doi TEXT NOT NULL REFERENCES publications(doi) ON DELETE CASCADE,
    position INTEGER NOT NULL, name TEXT NOT NULL, orcid TEXT, PRIMARY KEY (doi, position)
);
CREATE TABLE IF NOT EXISTS releases (
    url TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, published TEXT,
    description TEXT, credits TEXT, seconds INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS release_tracks (
    url TEXT NOT NULL REFERENCES releases(url) ON DELETE CASCADE,
    position INTEGER NOT NULL, title TEXT NOT NULL, seconds INTEGER NOT NULL,
    PRIMARY KEY (url, position)
);
CREATE TABLE IF NOT EXISTS citations (doi TEXT PRIMARY KEY, cited_by INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS apple_albums (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL, released TEXT, tracks INTEGER
);
CREATE TABLE IF NOT EXISTS positions (
    source TEXT NOT NULL, organization TEXT NOT NULL, title TEXT NOT NULL, description TEXT,
    started TEXT, finished TEXT, sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS education (
    school TEXT NOT NULL, degree TEXT, started TEXT, finished TEXT, sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS skills (name TEXT PRIMARY KEY, sort_order INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS certifications (
    name TEXT NOT NULL, authority TEXT, started TEXT, sort_order INTEGER NOT NULL
);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con


def rows(con: sqlite3.Connection, sql: str, *args) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args)]


def mark_fetched(con: sqlite3.Connection, source: str, url: str) -> None:
    con.execute(
        "INSERT INTO fetches (source, url) VALUES (?, ?) "
        "ON CONFLICT(source) DO UPDATE SET url = excluded.url, fetched_at = datetime('now')",
        (source, url),
    )
