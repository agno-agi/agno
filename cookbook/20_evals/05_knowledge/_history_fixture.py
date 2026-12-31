"""Tiny offline page index and scripted model for the history example.

The model asks for the full guide only if its excerpt lacks the setting.
Usage numbers are fixtures, never provider prices.
"""

from types import SimpleNamespace

from agno.knowledge.page import PageChanged, SearchHit, SearchResult
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.scorer.judge import BinaryJudgeResponse

URL = "https://example.org/history"
EXCERPT = "Enable history with add_history_to_context=True."
PAGE = EXCERPT + " Use num_history_runs=3 for the last three runs."


class Guide:
    async def asearch_pages(self, query, **kwargs):
        return SearchResult(
            results=(
                SearchHit(
                    path="/history.md",
                    url=URL,
                    title="History",
                    revision="r17",
                    chunk_id="intro",
                    content=EXCERPT,
                    score=1.0,
                    rank=1,
                ),
            )
        )

    async def aread_page(self, path, **kwargs):
        return SimpleNamespace(revision="r17") if path == "/history.md" else None

    async def aread_full_page(self, path, *, revision, max_chars, **kwargs):
        if path != "/history.md" or revision != "r17":
            raise PageChanged()
        return PAGE if len(PAGE) <= max_chars else None


def read_history() -> str:
    """Read the full history guide."""
    return PAGE


class ExampleModel(Model):
    def __init__(self, name):
        super().__init__(id=name, provider="example")

    def invoke(self, messages, **kwargs):
        usage = MessageMetrics(
            input_tokens=50, output_tokens=12, total_tokens=62, cost=0.002
        )
        if self.id == "judge":
            verdict = BinaryJudgeResponse(
                passed=True, reason="Both settings match the cited guide."
            )
            return ModelResponse(
                role="assistant",
                parsed=verdict,
                content=verdict.model_dump_json(),
                response_usage=usage,
            )
        if not any("num_history_runs" in str(m.content) for m in messages):
            call = {
                "id": "read",
                "type": "function",
                "function": {"name": "read_history", "arguments": "{}"},
            }
            return ModelResponse(
                role="assistant", tool_calls=[call], response_usage=usage
            )
        text = f"{PAGE} [1]({URL})\n\nSources: [History]({URL})"
        return ModelResponse(role="assistant", content=text, response_usage=usage)

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response
