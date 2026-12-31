"""Check persistence and media CLI guards without contacting a provider."""

import subprocess
import sys
from pathlib import Path

import pytest

STORAGE = Path(__file__).resolve().parents[2] / "10_storage"


def test_newsletter_reopens_the_same_issue(tmp_path: Path) -> None:
    def publish(*args: str) -> str:
        result = subprocess.run(
            [sys.executable, str(STORAGE / "00_quickstart/newsletter.py"), *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout

    assert "Saved runs: 1" in publish("Library hours")
    assert "Saved runs: 1" in publish("Swim meet", "--issue", "friday")
    assert "Saved runs: 2" in publish("Pool opens")
    monday = publish("Library hours")
    assert monday.count("- Library hours") == 1
    assert "- Pool opens" in monday
    assert "Swim meet" not in monday
    assert "Saved runs: 3" in monday


@pytest.mark.parametrize(
    "script,args,expected",
    [
        ("delete_s3_media", [], "Use --delete-example"),
        ("local_images", ["--persist-url"], "--persist-url requires --url"),
        ("s3_images", ["--url", "http://example.org/x.png"], "HTTPS"),
        ("gcs_images", ["--url", "file:///tmp/x.png"], "HTTPS"),
    ],
)
def test_media_guards(
    script: str,
    args: list[str],
    expected: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MEDIA_S3_BUCKET", raising=False)
    monkeypatch.delenv("MEDIA_GCS_BUCKET", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = subprocess.run(
        [sys.executable, str(STORAGE / "02_media" / f"{script}.py"), *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert expected in result.stderr
    assert not (tmp_path / "tmp").exists()
