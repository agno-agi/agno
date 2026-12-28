"""Compare a live tool result with its JSON replay using a local scripted model."""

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


def show_scores(scenario: str, run: RunOutput) -> None:
    saved = replay(run)
    if scenario == "plain":
        name_only = ToolCallScorer(["plain"])
        typed = ToolCallScorer(["plain"], validate_results=["plain"])
        print("Plain tool by name", name_only.score(run).passed)
        print("Plain tool with a schema requirement", typed.score(run).passed)
        return

    print(scenario)
    print("  live, using the registered schema", live.score(run).passed)
    print("  replay, using the tool name", live.score(saved).passed)
    print("  replay, supplying the schema", recorded.score(saved).passed)

    if scenario == "prose":
        output = OutputScorer(required=["30 days"], max_tool_calls=1)
        citations = CitationScorer("https://manual.example.org")
        policy = CodeScorer(lambda r, expected: r.content.startswith(expected))
        print("  answer mentions the deadline", output.score(run).passed)
        print("  citation format", citations.score(run).passed)
        print("  answer starts with the policy", policy.score(run, POLICY).passed)

        # Editing the text invalidates the original tool result's validation.
        if run.tools:
            run.tools[0].result = "Refunds take 60 days."
            print("  edited live result", live.score(run).passed)


async def score_async():
    run = await agent.arun("json")
    run.raise_for_status()
    print("Async JSON result", (await live.ascore(run)).passed)


if __name__ == "__main__":
    for scenario in ("prose", "json", "invalid", "error", "plain"):
        run = agent.run(scenario)
        run.raise_for_status()
        show_scores(scenario, run)
    asyncio.run(score_async())
