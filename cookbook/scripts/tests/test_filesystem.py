"""Exercise the FileSystem quickstart against an isolated SQLite file."""

import runpy
from pathlib import Path

QUICKSTART = Path(__file__).resolve().parents[2] / "13_filesystem/00_quickstart"


def test_track_links(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    example = runpy.run_path(str(QUICKSTART / "track_links.py"), run_name="__main__")

    assert example["result"].found == ["https://example.com/a"]
    assert example["result"].missing == ["https://example.com/c"]
    assert example["fs"].read("seen/links.txt").splitlines() == [
        "https://example.com/a",
        "https://example.com/b",
        "https://example.com/c",
    ]
    assert "Still missing: []" in capsys.readouterr().out
