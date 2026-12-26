"""Nothing personal gets in from LinkedIn, and nothing personal gets out."""
import zipfile

import pytest

from portfolio.check import NEVER, problems
from portfolio.linkedin import import_export

EXPORT = {
    "Positions.csv": "Company Name,Title,Description,Location,Started On,Finished On\n"
                     "Org,Engineer,Built things,SECRET-place,Jan 2020,\n",
    "Education.csv": "School Name,Start Date,End Date,Notes,Degree Name,Activities\nU,2010,2014,SECRET-notes,BA,\n",
    "Skills.csv": "Name\nSQL\nSQL\nPython\n",
    "Profile.csv": "First Name,Address,Birth Date\nX,SECRET-address,SECRET-date\n",
    "PhoneNumbers.csv": "Number\nSECRET-phone\n",
    "messages.csv": "FROM,CONTENT\nY,SECRET-message\n",
}


def export(tmp_path, files):
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return path


def test_linkedin_import_keeps_only_what_a_cv_needs(con, tmp_path):
    for _ in range(2):  # importing again replaces, never doubles
        import_export(con, export(tmp_path, EXPORT))
    assert con.execute("SELECT count(*) FROM positions WHERE source = 'linkedin'").fetchone()[0] == 1
    assert con.execute("SELECT count(*) FROM skills").fetchone()[0] == 2
    assert tuple(con.execute("SELECT * FROM education").fetchone()) == ("U", "BA", "2010", "2014", 0)
    assert "SECRET" not in "\n".join(con.iterdump())


def test_a_changed_export_stops_the_import(con, tmp_path):
    with pytest.raises(SystemExit):
        import_export(con, export(tmp_path, {"Positions.csv": "Company,Title\nOrg,Engineer\n"}))


@pytest.mark.parametrize("text", [
    "me" + "@" + "mail.net", "(919) 555" + "-0100", "+1 919 555" + " 0100", "919-555" + "-0100", "12 Oak" + " Street",
    "123-45" + "-6789", "ghp_" + "a" * 36, "/Users" + "/someone/x",
])
def test_the_check_finds(text):
    assert problems("README.md", f"before {text} after")


@pytest.mark.parametrize("text", [
    "0009-0009-3625-5121", "10.60752/102376.35297437", "a@example.com", "1x@users.noreply.github.com",
    "https://music.apple.com/us/album/the-one/1728832117", "2026-12-17", "In C, 1964",
])
def test_the_check_allows(text):
    assert not problems("README.md", text)


def test_the_check_finds_your_terms_and_never_repeats_them():
    found = problems("docs/index.html", "lives on maple ROW", ["Maple Row"])
    assert found and "maple" not in str(found).lower()


def test_pages_load_nothing_from_other_sites():
    assert problems("docs/index.html", '<script src="https://cdn.example.com/x.js"></script>')
    assert not problems("docs/index.html", '<a href="https://example.com/">link</a>')


def test_private_files_are_never_published():
    assert all(NEVER.search(f) for f in ["data/site.db", "export.zip", ".env", "a/.env.local", ".claude/CLAUDE.md", "cv.docx"])
    assert not any(NEVER.search(f) for f in ["docs/index.html", "content/site.toml", ".gitignore"])
