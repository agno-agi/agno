"""Check agent cookbook behavior with local fixtures."""

import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

AGENTS = Path(__file__).resolve().parents[2] / "02_agents"


@pytest.mark.parametrize(
    "status, price",
    [
        ("available", None),
        ("unavailable", 12.5),
        ("available", 0),
        ("available", float("inf")),
    ],
)
def test_invalid_quotes_cannot_reach_the_total(status, price):
    pytest.importorskip("yfinance")
    example = runpy.run_path(str(AGENTS / "01_input_output/structured_quote.py"))
    with pytest.raises(ValidationError):
        example["StockAnalysis"](
            ticker="NVDA", current_price=price, status=status, summary="Fixture"
        )


def test_support_replays_the_first_turn(monkeypatch, tmp_path):
    pytest.importorskip("sqlalchemy")
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.models.response import ModelResponse

    calls = []

    def answer(self, messages, **kwargs):
        assert self.store is False
        calls.append([message.content for message in messages])
        return ModelResponse(
            role="assistant", content="Phone" if len(calls) == 1 else "Email"
        )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(model, "invoke", answer)
    runpy.run_path(
        str(AGENTS / "02_context_management/support_context.py"), run_name="__main__"
    )
    assert len(calls) == 2
    assert calls[1][-3:] == [
        "Can I call support?",
        "Phone",
        "What other option do I have?",
    ]


def test_profile_without_preferred_name_stops_before_badge(monkeypatch, tmp_path):
    pytest.importorskip("sqlalchemy")
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.agent import Agent
    from agno.models.response import ModelResponse

    replies = iter(
        [
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "save_name",
                        "type": "function",
                        "function": {
                            "name": "update_profile",
                            "arguments": '{"name":"Alexandra"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="Saved your name."),
        ]
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(model, "invoke", lambda *args, **kwargs: next(replies))
    monkeypatch.setattr(
        Agent,
        "print_response",
        lambda *args, **kwargs: pytest.fail("Asked for a badge"),
    )
    with pytest.raises(RuntimeError, match="did not save a preferred name"):
        runpy.run_path(
            str(AGENTS / "05_memory_and_learning/learning_machine.py"),
            run_name="__main__",
        )


@pytest.mark.parametrize(
    "query, expected",
    [("pYtHon", "list comprehension"), ("Rust", "iterator"), ("Ruby", "Matches: []")],
)
def test_search_articles_locally(query, expected, monkeypatch, capsys):
    from agno.agent import Agent

    script = AGENTS / "06_knowledge/custom_retriever.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", [str(script), "--search", query])
    monkeypatch.setattr(
        Agent, "__init__", lambda *args, **kwargs: pytest.fail("Created an agent")
    )
    runpy.run_path(str(script), run_name="__main__")
    assert expected in capsys.readouterr().out


@pytest.mark.parametrize("name", ["output_guardrail", "deepkeep_ai_firewall"])
def test_output_check_does_not_display_rejected_text(name, monkeypatch, capsys):
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.exceptions import OutputCheckError
    from agno.models.response import ModelResponse

    def firewall(*, pre_model=None, post_model=None):
        def screen_request(run_input):
            pass

        def screen_reply(run_output):
            raise OutputCheckError("Rejected by the sample policy.")

        return screen_reply if post_model else screen_request

    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    if name == "deepkeep_ai_firewall":
        for setting in ("API_KEY", "BASE_URL", "INPUT_MODEL", "OUTPUT_MODEL"):
            monkeypatch.setenv("DEEPKEEP_" + setting, "fixture")
        monkeypatch.setitem(
            sys.modules, "agno_deepkeep", SimpleNamespace(DeepKeepGuardrail=firewall)
        )
    reply = ModelResponse(role="assistant", content="hidden-example")
    monkeypatch.setattr(model, "invoke", lambda *args, **kwargs: reply)
    with pytest.raises(SystemExit, match="No reply") as error:
        runpy.run_path(
            str(AGENTS / "07_guardrails" / f"{name}.py"), run_name="__main__"
        )

    captured = capsys.readouterr()
    assert "hidden-example" not in captured.out + captured.err + str(error.value)


@pytest.mark.parametrize("asynchronous", [False, True])
def test_headline_approval_requires_one_call(asynchronous, monkeypatch, tmp_path):
    pytest.importorskip("sqlalchemy")
    if asynchronous:
        pytest.importorskip("aiosqlite")
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.models.response import ModelResponse

    reply = ModelResponse(
        role="assistant",
        tool_calls=[
            {
                "id": f"lookup-{count}",
                "type": "function",
                "function": {
                    "name": "get_top_hackernews_stories",
                    "arguments": json.dumps({"num_stories": count}),
                },
            }
            for count in (1, 2)
        ],
    )

    async def request_both(*args, **kwargs):
        return reply

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(model, "invoke", lambda *args, **kwargs: reply)
    monkeypatch.setattr(model, "ainvoke", request_both)
    monkeypatch.setattr(
        "builtins.input",
        lambda prompt: pytest.fail("Asked to approve only the first lookup"),
    )

    name = "approval_async" if asynchronous else "approval_basic"
    with pytest.raises(RuntimeError, match="exactly one tool call"):
        runpy.run_path(str(AGENTS / "10_approvals" / f"{name}.py"), run_name="__main__")


def test_each_draft_requires_its_own_decision(monkeypatch, capsys):
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.models.response import ModelResponse

    def draft(title):
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": title,
                    "type": "function",
                    "function": {
                        "name": "publish_research_brief",
                        "arguments": json.dumps(
                            {"title": title, "summary": "Pilot data"}
                        ),
                    },
                }
            ],
        )

    decisions = iter(("y", ""))
    replies = iter(
        (
            draft("First"),
            draft("Second"),
            ModelResponse(role="assistant", content="Done"),
        )
    )
    results = []

    def next_reply(self, messages, **kwargs):
        results.extend(m.content for m in messages if m.role == "tool")
        return next(replies)

    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(model, "invoke", next_reply)
    monkeypatch.setattr("builtins.input", lambda prompt: next(decisions))
    runpy.run_path(
        str(AGENTS / "09_human_in_the_loop/approve_research_brief.py"),
        run_name="__main__",
    )
    assert capsys.readouterr().out.count("Review this draft") == 2
    assert any("Simulated publication of 'First'" in str(result) for result in results)
    assert not any(
        "Simulated publication of 'Second'" in str(result) for result in results
    )
    assert any("declined" in str(result) for result in results)


@pytest.mark.parametrize(
    "script, suffix",
    [
        ("audio_input_output", "wav"),
        ("audio_sentiment_analysis", "wav"),
        ("audio_to_text", "mp3"),
        ("transcribe_with_tool", "wav"),
        ("image_detail", "jpeg"),
        ("image_to_audio", "jpg"),
        ("image_to_structured_output", "png"),
        ("image_to_text", "jpeg"),
        ("video_caption", "mp4"),
    ],
)
def test_empty_media_stops_before_request(
    script, suffix, tmp_path, monkeypatch, capsys
):
    if script in {"audio_input_output", "image_to_audio"}:
        pytest.importorskip("openai")
    from agno.agent import Agent

    path = AGENTS / "11_multimodal" / f"{script}.py"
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


def test_catalog_requires_lookup(monkeypatch, capsys):
    pytest.importorskip("sqlalchemy")
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.models.response import ModelResponse

    def skip_tool(self, *args, **kwargs):
        return ModelResponse(role="assistant", content="I have no catalog.")

    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(model, "invoke", skip_tool)
    with pytest.raises(RuntimeError, match="fetch_catalog"):
        runpy.run_path(
            str(AGENTS / "20_result_offloading/offload_tool_results.py"),
            run_name="__main__",
        )
    assert "Saved tool message" not in capsys.readouterr().out
