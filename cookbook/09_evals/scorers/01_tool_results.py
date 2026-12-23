"""Exercise typed tool calls, scoring and JSON replay without a provider or database."""

import asyncio
import json

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.agent import RunOutput
from agno.scorer import CitationScorer, CodeScorer, OutputScorer, ToolCallScorer
from agno.tools import ToolResult, tool
from pydantic import BaseModel

POLICY = "Refunds take 30 days."
URL = "https://manual.example.org/returns"


class Policy(BaseModel):
    days: int


@tool(output_schema=Policy)
def lookup(scenario: str) -> ToolResult:
    """Return the refund policy for the selected test scenario."""
    if scenario == "error":
        return ToolResult(content="Service unavailable", is_error=True)

    data = {"days": "unknown" if scenario == "invalid" else 30}
    text = json.dumps(data) if scenario == "json" else POLICY
    return ToolResult(content=text, structured_content=data)


def plain() -> str:
    """Return the same policy without a structured contract."""
    return POLICY


class OfflineModel(Model):
    """Script only the provider responses. Agno executes the tools and builds the run."""

    def invoke(self, *, messages, **kwargs):
        last = messages[-1]
        if last.role == "tool":
            return ModelResponse(
                role="assistant",
                content=f"{last.content} [1]({URL})\n\nSources: [Returns]({URL})",
            )
        scenario = last.content
        name = "plain" if scenario == "plain" else "lookup"
        args = {} if name == "plain" else {"scenario": scenario}
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": f"call-{scenario}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }
            ],
        )

    async def ainvoke(self, **kwargs):
        return self.invoke(**kwargs)

    def invoke_stream(self, **kwargs):
        yield self.invoke(**kwargs)

    async def ainvoke_stream(self, **kwargs):
        yield await self.ainvoke(**kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response, **kwargs):
        return response


agent = Agent(
    model=OfflineModel(id="offline", name="Offline", provider="local"),
    tools=[lookup, plain],
    telemetry=False,
)
live = ToolCallScorer(expected_tools=["lookup"], validate_results=["lookup"])
recorded = ToolCallScorer(
    expected_tools=["lookup"], validate_results={"lookup": Policy}
)


def replay(run: RunOutput) -> RunOutput:
    return RunOutput.from_dict(json.loads(json.dumps(run.to_dict())))


def check_results(path: str, scenario: str, run: RunOutput) -> None:
    assert run.tools and len(run.tools) == 1
    call = run.tools[0]
    saved = replay(run)
    assert saved.tools and saved.tools[0].result == call.result
    if scenario == "plain":
        assert call.result == POLICY and ToolCallScorer(["plain"]).score(run).passed
        assert (
            not ToolCallScorer(["plain"], validate_results=["plain"]).score(run).passed
        )
        print(path, "plain tool still works without a schema")
        return

    assert call.tool_name == "lookup"
    assert bool(call.tool_call_error) == (scenario in ("invalid", "error"))
    verdicts = (
        live.score(run).passed,
        live.score(saved).passed,
        recorded.score(saved).passed,
    )
    print(path, scenario, repr(call.result), verdicts)
    assert verdicts == (scenario in ("prose", "json"), False, scenario == "json")
    if scenario == "prose":
        assert call.result == POLICY
        assert OutputScorer(required=["30 days"], max_tool_calls=1).score(run).passed
        assert CitationScorer("https://manual.example.org").score(run).passed
        assert (
            CodeScorer(lambda r, expected: r.content.startswith(expected))
            .score(run, POLICY)
            .passed
        )
        call.result = "Refunds take 60 days."
        assert not live.score(run).passed


scenarios = ("prose", "json", "invalid", "error", "plain")


async def check_async() -> None:
    for scenario in scenarios:
        run = await agent.arun(scenario)
        assert (await live.ascore(run)).passed == (scenario in ("prose", "json"))
        check_results("async", scenario, run)


if __name__ == "__main__":
    print("Verdicts in order (live by name, replay by name, replay with schema)")
    for scenario in scenarios:
        check_results("sync", scenario, agent.run(scenario))
    asyncio.run(check_async())
    print("All sync, async and replay checks passed.")
