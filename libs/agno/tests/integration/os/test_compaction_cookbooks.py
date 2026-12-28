"""Exercise the REST client without sending research questions to a model."""

import runpy
from pathlib import Path

import httpx
import pytest

CLIENT = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/28_compaction/rest_api_compaction.py"


@pytest.mark.parametrize("outcome", ["compacted", "nothing_to_fold", "missing", "failed", "changed"])
def test_manual_compaction(outcome, monkeypatch):
    calls = []
    questions = 0
    summaries = 0

    def respond(request):
        nonlocal questions, summaries
        calls.append(request.url.path)
        if request.url.path.endswith("/runs"):
            questions += 1
            return httpx.Response(200, json={"status": "ERROR" if outcome == "failed" else "COMPLETED"})
        if request.method == "GET":
            content = "edited" if outcome == "changed" and summaries else "original"
            return httpx.Response(200, json={"chat_history": [{"content": content}]})
        assert request.url.path.endswith("/compact")
        if not questions or outcome == "missing":
            return httpx.Response(404)
        summaries += 1
        status = "already_compacted" if summaries > 1 else outcome
        return httpx.Response(
            200, json={"status": status, "compacted": status in ("compacted", "changed"), "message": status}
        )

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    monkeypatch.delenv("AGENT_OS_BASE_URL", raising=False)
    example = runpy.run_path(str(CLIENT))
    if outcome == "failed":
        with pytest.raises(RuntimeError, match="ERROR"):
            example["main"]()
        assert questions == 1
    elif outcome == "missing":
        with pytest.raises(httpx.HTTPStatusError) as exc:
            example["main"]()
        assert exc.value.response.status_code == 404
    elif outcome == "changed":
        with pytest.raises(RuntimeError, match="conversation changed"):
            example["main"]()
    else:
        example["main"]()
        assert questions == len(example["QUESTIONS"])
        assert summaries == (2 if outcome == "compacted" else 1)
    assert calls[0].endswith("/compact")
