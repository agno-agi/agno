"""Check the tool catalog and its offline starting points."""

import ast
import re
import runpy
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "91_tools"


def test_catalog_links_to_each_guide_and_one_script():
    catalog = (TOOLS / "README.md").read_text()
    for guide in TOOLS.glob("*/README.md"):
        folder = guide.parent
        rows = [row for row in catalog.splitlines() if f"]({folder.name}/)" in row]
        assert len(rows) == 1, folder
        links = re.findall(r"\]\(([^)]+\.py)\)", rows[0])
        assert len(links) == 1, folder
        example = TOOLS / links[0]
        assert example.is_file() and folder in example.parents, example


def test_direct_invocation_needs_no_model(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    runpy.run_path(
        str(TOOLS / "building_tools/direct_invocation.py"), run_name="__main__"
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == ["Sunny in London"] * 2
    assert [ast.literal_eval(line) for line in lines[2:]] == [
        {"city": "London", "celsius": 18},
        {"city": "London", "celsius": 18},
    ]


@pytest.mark.parametrize(
    ("script", "module", "flag"),
    [
        ("public_data/x_tools.py", "agno.tools.x", "--home"),
        ("productivity/notion_tools.py", "agno.tools.notion", "--add-sample"),
    ],
)
def test_help_without_optional_sdk(script, module, flag, monkeypatch, capsys):
    path = TOOLS / script
    monkeypatch.setitem(sys.modules, module, None)
    monkeypatch.setattr(sys, "argv", [str(path), "--help"])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(path), run_name="__main__")
    assert result.value.code == 0
    assert flag in capsys.readouterr().out


@pytest.mark.parametrize(
    ("script", "module", "key"),
    [
        ("media/fal_tools.py", "agno.tools.fal", "FAL_KEY"),
        ("speech/elevenlabs_tools.py", "agno.tools.eleven_labs", "ELEVEN_LABS_API_KEY"),
    ],
)
def test_missing_key_before_provider_setup(script, module, key, monkeypatch):
    monkeypatch.delenv(key, raising=False)
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(SystemExit, match=key):
        runpy.run_path(str(TOOLS / script), run_name="__main__")
