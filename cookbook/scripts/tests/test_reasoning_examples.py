"""Exercise the reasoning examples' local failure paths without provider SDKs."""

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2] / "16_reasoning"
STREAM_EXAMPLES = [
    *sorted((ROOT / "02_models").glob("*/*reasoning_stream.py")),
    ROOT / "01_tools/capture_with_knowledge.py",
]


@pytest.fixture
def clients(monkeypatch):
    agent = MagicMock()
    store = MagicMock()
    store.get_count.return_value = 1
    monkeypatch.setitem(sys.modules, "agno.agent", SimpleNamespace(Agent=agent))
    monkeypatch.setitem(
        sys.modules,
        "agno.vectordb.qdrant",
        SimpleNamespace(Qdrant=lambda **kwargs: store),
    )
    for module in (
        "agno.models.anthropic",
        "agno.models.azure.openai_chat",
        "agno.models.google",
        "agno.models.openai",
        "agno.knowledge.embedder.openai",
        "agno.knowledge.knowledge",
        "agno.tools.knowledge",
        "agno.team",
    ):
        monkeypatch.setitem(sys.modules, module, MagicMock())
    return agent, store


@pytest.mark.parametrize(
    "script",
    [
        "01_tools/knowledge_tools.py",
        "01_tools/capture_with_knowledge.py",
        "01_tools/combine_toolkits.py",
        "04_teams/knowledge_tool_team.py",
    ],
)
def test_empty_workshop_index_stops_before_model_calls(script, clients):
    agent, store = clients
    store.get_count.return_value = 0
    with pytest.raises(SystemExit, match="workshop index is empty"):
        runpy.run_path(str(ROOT / script), run_name="__main__")
    agent.assert_not_called()


@pytest.mark.parametrize(
    "path", STREAM_EXAMPLES, ids=lambda p: str(p.relative_to(ROOT))
)
@pytest.mark.parametrize("complete", [False, True])
def test_stream_requires_completion(path, complete, clients, capsys):
    from agno.run.agent import RunEvent

    agent, _ = clients
    events = [SimpleNamespace(event=RunEvent.run_content, content="Answer")]
    if complete:
        events.append(
            SimpleNamespace(event=RunEvent.run_completed, reasoning_content=None)
        )

    async def stream(*args, **kwargs):
        for event in events:
            yield event

    agent.return_value.run.side_effect = lambda *args, **kwargs: (
        iter(events) if kwargs.get("stream") else MagicMock()
    )
    agent.return_value.arun = stream
    if complete:
        runpy.run_path(str(path), run_name="__main__")
        assert "Answer\nReasoning characters returned: 0" in capsys.readouterr().out
    else:
        with pytest.raises(RuntimeError, match="without a completion event"):
            runpy.run_path(str(path), run_name="__main__")
