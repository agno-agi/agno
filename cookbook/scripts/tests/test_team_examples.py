"""Offline checks for the Team cookbook."""

import asyncio
import json
import runpy
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

TEAMS = Path(__file__).resolve().parents[2] / "03_teams"


@pytest.mark.parametrize("limit", [2, 3, 20, 21])
def test_research_brief_before_search(monkeypatch, capsys, limit):
    path = TEAMS / "03_structured_input_output/input_schema.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(sys.modules, "agno.tools.hackernews", None)
    monkeypatch.setitem(sys.modules, "agno.tools.websearch", None)
    monkeypatch.setattr(
        sys, "argv", [str(path), "--validate-only", "--max-sources", str(limit)]
    )
    if limit in (2, 21):
        with pytest.raises(ValidationError, match="max_sources"):
            runpy.run_path(str(path), run_name="__main__")
    else:
        runpy.run_path(str(path), run_name="__main__")
        brief = json.loads(capsys.readouterr().out)
        assert brief["max_sources"] == limit
        assert brief["include_recent_only"] is True


@pytest.mark.parametrize(
    "project, expected, excluded",
    [
        ("general", "release owner", "store review"),
        ("mobile", "store review", "release owner"),
        ("desktop", "No checklist", "store review"),
    ],
)
def test_release_preview_without_a_team(
    monkeypatch, capsys, project, expected, excluded
):
    from agno.team import Team

    path = TEAMS / "04_knowledge/team_with_custom_retriever.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(
        Team, "__init__", lambda *a, **kw: pytest.fail("Created a team")
    )
    monkeypatch.setattr(sys, "argv", [str(path), "--search", project])
    runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    assert expected in output and excluded not in output


def test_team_compares_local_history(monkeypatch, tmp_path, capsys):
    pytest.importorskip("sqlalchemy")
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.models.response import ModelResponse

    prompts = []

    def answer(self, messages, **kwargs):
        assert self.store is False
        prompts.append([m.content for m in messages])
        return ModelResponse(role="assistant", content="Sample reply")

    path = TEAMS / "06_session/persistent_session.py"
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(sys, "argv", [str(path)])
    monkeypatch.setattr(model, "invoke", answer)
    monkeypatch.setitem(sys.modules, "agno.db.postgres", None)
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(path), run_name="__main__")
    assert len(prompts) == 4
    assert "Sample reply" not in prompts[1]
    assert prompts[3][-3:] == [
        "Tell me a fact about Neptune.",
        "Sample reply",
        "Which planet did I choose?",
    ]
    assert capsys.readouterr().out.count("Saved messages:") == 2


@pytest.mark.parametrize("text", ["", "   ", None])
def test_empty_contribution_cannot_earn_credit(text):
    from agno.exceptions import OutputCheckError
    from agno.run import RunStatus
    from agno.run.agent import RunOutput
    from agno.run.team import TeamRunOutput

    hooks = runpy.run_path(str(TEAMS / "12_hooks/post_hook_output.py"))
    engineer = RunOutput(
        agent_id="engineer", status=RunStatus.completed, content="Start a pilot."
    )
    designer = RunOutput(agent_id="designer", status=RunStatus.completed, content=text)
    result = TeamRunOutput(
        member_responses=[engineer, designer],
        content="Compare two font sizes with ten readers. " * 3,
    )
    with pytest.raises(OutputCheckError, match="Both specialists"):
        hooks["check_contributions"](result)
    designer.content = "Measure reading speed."
    hooks["check_contributions"](result)


def test_remote_team_preserves_cancellation(monkeypatch):
    pytest.importorskip("fastapi")
    from agno.run.team import RunCancelledEvent, RunCompletedEvent
    from agno.team import RemoteTeam

    async def cancelled(self, *args, **kwargs):
        yield RunCancelledEvent(reason="Stopped by the organizer")
        yield RunCompletedEvent()

    monkeypatch.setattr(RemoteTeam, "arun", cancelled)
    script = runpy.run_path(str(TEAMS / "13_run_control/remote_team.py"))
    with pytest.raises(RuntimeError, match="Stopped by the organizer"):
        asyncio.run(script["ask"](stream=True))


@pytest.mark.parametrize("name", ["prompt_injection", "pii_detection"])
def test_local_guardrails_stop_before_generation(monkeypatch, capsys, name):
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    path = TEAMS / "18_guardrails" / f"{name}.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(
        model, "invoke", lambda *args, **kwargs: pytest.fail("Generated a reply")
    )
    monkeypatch.setattr(sys, "argv", [str(path)])
    runpy.run_path(str(path), run_name="__main__")
    assert "ERROR" in capsys.readouterr().out


def test_missing_classroom_image_stops_before_moderation(monkeypatch, capsys, tmp_path):
    pytest.importorskip("openai")
    path = TEAMS / "18_guardrails/openai_moderation.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(
        sys, "argv", [str(path), "--image", str(tmp_path / "missing.jpg")]
    )
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(path), run_name="__main__")
    assert exc.value.code == 2
    assert "readable JPEG" in capsys.readouterr().err


@pytest.mark.parametrize(
    "script, suffix",
    [
        ("audio_sentiment_analysis", "wav"),
        ("audio_to_text", "mp3"),
        ("image_to_structured_output", "png"),
        ("image_to_text", "jpeg"),
        ("video_caption_generation", "mp4"),
    ],
)
def test_empty_media_stops_before_request(
    script, suffix, tmp_path, monkeypatch, capsys
):
    from agno.agent import Agent

    path = TEAMS / "19_multimodal" / f"{script}.py"
    empty = tmp_path / f"empty.{suffix}"
    empty.touch()
    monkeypatch.setattr(sys, "argv", [str(path), str(empty)])
    monkeypatch.setattr(
        Agent, "__init__", lambda *args, **kwargs: pytest.fail("Created an agent")
    )
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(path), run_name="__main__")
    assert error.value.code == 2
    assert "nonempty" in capsys.readouterr().err


def test_session_metrics_requires_url_only_for_postgres(monkeypatch):
    path = TEAMS / "22_metrics/team_session_metrics.py"
    monkeypatch.delenv("COOKBOOK_DB_URL", raising=False)
    monkeypatch.setitem(sys.modules, "agno.db.postgres", None)
    monkeypatch.setattr(sys, "argv", [str(path), "--postgres"])
    with pytest.raises(SystemExit, match="COOKBOOK_DB_URL"):
        runpy.run_path(str(path), run_name="__main__")
