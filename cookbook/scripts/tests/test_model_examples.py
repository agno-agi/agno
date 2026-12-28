"""Exercise model examples without installing provider SDKs or making requests."""

import re
import runpy
import sys
from pathlib import Path

import pytest

MODELS = Path(__file__).resolve().parents[2] / "90_models"


@pytest.mark.parametrize(
    "script",
    [
        "groq/basic.py",
        "groq/tool_use.py",
        "mistral/async_tool_use.py",
        "mistral/basic.py",
        "mistral/structured_output.py",
        "mistral/tool_use.py",
    ],
)
def test_help_before_provider_setup(script, monkeypatch, capsys, tmp_path):
    path = MODELS / script
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, f"agno.models.{path.parent.name}", None)
    monkeypatch.setitem(sys.modules, "agno.tools.newspaper4k", None)
    monkeypatch.setattr(sys, "argv", [str(path), "--help"])

    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(path), run_name="__main__")

    assert result.value.code == 0
    assert path.name in capsys.readouterr().out


def test_model_catalog_links_to_each_guide_and_a_first_script():
    readme = (MODELS / "README.md").read_text()
    catalog = readme.split("## Providers\n", 1)[1].split("\n## ", 1)[0]
    for guide in sorted(MODELS.glob("*/README.md")):
        folder = guide.parent
        rows = [line for line in catalog.splitlines() if f"]({folder.name}/)" in line]
        assert len(rows) == 1, guide
        if any(folder.rglob("*.py")):
            scripts = re.findall(r"\]\(([^)]+\.py)\)", rows[0])
            assert any(
                (MODELS / path).is_file() and folder in (MODELS / path).parents
                for path in scripts
            ), guide
