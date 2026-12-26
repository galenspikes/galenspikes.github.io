"""Import a LinkedIn data export.

The export also holds messages, contacts, phone numbers, an address and a birth date. Only the
files and columns named in WANTED are ever read; everything else stays unopened in the zip.
"""
import csv
import io
import zipfile
from pathlib import Path

from .db import mark_fetched

WANTED = {
    "Positions.csv": ["Company Name", "Title", "Description", "Started On", "Finished On"],
    "Education.csv": ["School Name", "Degree Name", "Start Date", "End Date"],
    "Skills.csv": ["Name"],
    "Certifications.csv": ["Name", "Authority", "Started On"],
}


def read_export(path: Path) -> dict[str, list[dict]]:
    """The wanted columns of the wanted files. A file missing from the export gives no rows."""
    out: dict[str, list[dict]] = {name: [] for name in WANTED}
    with zipfile.ZipFile(path) as z:
        for member in z.namelist():
            name = member.rsplit("/", 1)[-1]
            if name not in WANTED:
                continue
            reader = csv.DictReader(io.StringIO(z.read(member).decode("utf-8-sig")))
            missing = set(WANTED[name]) - set(reader.fieldnames or [])
            if missing:
                raise SystemExit(f"{name} has no column {sorted(missing)}: LinkedIn changed its export")
            out[name] = [{c: (row[c] or "").strip() or None for c in WANTED[name]} for row in reader]
    return out


def import_export(con, path: Path) -> dict[str, int]:
    data = read_export(path)
    if not any(data.values()):
        raise SystemExit("Nothing to import: is this the LinkedIn data export?")
    with con:
        if data["Positions.csv"]:
            con.execute("DELETE FROM positions WHERE source = 'linkedin'")
            con.executemany(
                "INSERT INTO positions VALUES ('linkedin', ?, ?, ?, ?, ?, ?)",
                [(*r.values(), i) for i, r in enumerate(data["Positions.csv"])],
            )
        if data["Education.csv"]:
            con.execute("DELETE FROM education")
            con.executemany("INSERT INTO education VALUES (?, ?, ?, ?, ?)",
                            [(*r.values(), i) for i, r in enumerate(data["Education.csv"])])
        if data["Skills.csv"]:
            con.execute("DELETE FROM skills")
            con.executemany("INSERT OR IGNORE INTO skills VALUES (?, ?)",
                            [(*r.values(), i) for i, r in enumerate(data["Skills.csv"])])
        if data["Certifications.csv"]:
            con.execute("DELETE FROM certifications")
            con.executemany("INSERT INTO certifications VALUES (?, ?, ?, ?)",
                            [(*r.values(), i) for i, r in enumerate(data["Certifications.csv"])])
        mark_fetched(con, "linkedin", "LinkedIn data export")
    return {name: len(r) for name, r in data.items()}
