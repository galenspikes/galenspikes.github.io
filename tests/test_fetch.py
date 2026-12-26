import pytest

from portfolio.fetch import parse_release, plain, seconds

ALBUM = """<script type="application/ld+json">{"@type": "MusicAlbum", "name": "N", "description": "Two\\nlines",
"track": {"itemListElement": [{"position": 1, "item": {"name": "a", "duration": "P00H06M54S"}},
{"position": 2, "item": {"name": "b", "duration": "P01H00M01S"}}]}}</script>"""


def test_album():
    r = parse_release(ALBUM)
    assert (r["kind"], r["seconds"], r["description"]) == ("album", 414 + 3601, "Two lines")
    assert r["tracks"][0] == (1, "a", 414)


def test_a_duration_in_another_form_is_an_error_not_a_zero():
    with pytest.raises(ValueError):
        seconds("6:54")


def test_plain():
    assert plain("a<br><br>b &amp; c") == "a b & c" and plain("") is None
