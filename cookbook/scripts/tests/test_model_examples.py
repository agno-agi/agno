"""Exercise model examples without installing provider SDKs or making requests."""

import re
import runpy
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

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


def test_decision_guardrail_rejects_blank_post_before_model_call(
    monkeypatch, capsys, tmp_path
):
    pytest.importorskip("sqlalchemy")
    from agno.models.typesafe import Jev

    requests = []

    def decide(self, body):
        requests.append(body)
        return {
            "model": self.id,
            "answers": {
                "spam": {"type": "noul", "noul": 0.98 if len(requests) == 1 else 0.01},
                "abusive": {"type": "noul", "noul": 0.01},
            },
            "usage": {"input_tokens": 12, "output_tokens": 0},
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Jev, "_request", decide)
    path = MODELS / "typesafe/agent_with_guardrail.py"
    runpy.run_path(str(path))
    assert not requests
    result = runpy.run_path(str(path), run_name="__main__")
    assert not Path(result["folder"]).exists()
    out = capsys.readouterr().out
    assert len(requests) == 2, out
    assert "spam=True" in out and "spam=False" in out, out
    assert "status=ERROR content=Empty post" in out, out
    assert "Runs stored in session: 3" in out, out
    assert not list(tmp_path.rglob("*.db"))


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("allow_refusals", [False, True])
def test_ticket_with_refused_severity(monkeypatch, capsys, use_async, allow_refusals):
    pytest.importorskip("openai")
    from agno.models.openai import OpenAIDecisions

    response = {
        "answers": [
            {"type": "predicate", "name": "urgent", "probability": 0.95},
            {
                "type": "choice",
                "name": "area",
                "choice": "technical",
                "probabilities": [
                    {"value": "technical", "probability": 0.9},
                    {"value": "billing", "probability": 0.05},
                    {"value": "sales", "probability": 0.05},
                ],
            },
            {"type": "refusal", "name": "severity"},
        ]
    }
    sync = Mock(return_value=response)
    asynchronous = AsyncMock(return_value=response)
    monkeypatch.setattr(OpenAIDecisions, "_request", sync)
    monkeypatch.setattr(OpenAIDecisions, "_arequest", asynchronous)
    path = MODELS / "openai/decisions/schema.py"
    argv = [str(path)]
    if use_async:
        argv.append("--async")
    if allow_refusals:
        argv.append("--allow-refusals")
    monkeypatch.setattr(sys, "argv", argv)

    if allow_refusals:
        runpy.run_path(str(path), run_name="__main__")
        assert "severity=None" in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit, match="Refused questions.*severity"):
            runpy.run_path(str(path), run_name="__main__")

    assert sync.call_count == (0 if use_async else 1)
    assert asynchronous.await_count == (1 if use_async else 0)
