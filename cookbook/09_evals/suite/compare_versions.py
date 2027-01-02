"""Compare a published version with a draft offline, without changing the live pointer."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS
from agno.registry import Registry
from fastapi.testclient import TestClient


def lookup_policy() -> str:
    """Check the return window."""
    return "You have 30 days."


class OfflineModel(Model):
    """Script the provider responses. Agno executes the tool and scores each run."""

    def invoke(self, *, messages, **kwargs):
        if messages[-1].role == "tool":
            return ModelResponse(role="assistant", content=messages[-1].content)
        if "Use lookup_policy" in str(messages[0].content):
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "policy",
                        "type": "function",
                        "function": {"name": "lookup_policy", "arguments": "{}"},
                    }
                ],
            )
        return ModelResponse(role="assistant", content="I think you have 14 days.")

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


def compare_versions(db):
    model = OfflineModel(id="offline", name="Offline", provider="local")
    registry = Registry(models=[model], tools=[lookup_policy])
    agent = Agent(
        id="returns",
        model=model,
        tools=[lookup_policy],
        telemetry=False,
        instructions="Answer briefly.",
    )
    published = agent.save(db=db, stage="published")
    agent.instructions = "Use lookup_policy before answering."
    draft = agent.save(db=db, stage="draft")
    app = AgentOS(db=db, registry=registry, telemetry=False).get_app()
    client = TestClient(app)

    suite = {
        "name": "Returns",
        "cases": [
            {
                "agent_id": "returns",
                "name": "deadline",
                "input": "How long can I wait to return a lamp?",
                "expected_tool_calls": ["lookup_policy"],
            }
        ],
    }
    baseline = client.post("/eval-suites", json={**suite, "version": published})
    baseline.raise_for_status()
    candidate = client.post("/eval-suites", json={**suite, "version": draft})
    candidate.raise_for_status()
    response = client.get(
        f"/eval-runs/{candidate.json()['id']}/comparison",
        params={"baseline_run_id": baseline.json()["id"]},
    )
    response.raise_for_status()
    result = response.json()
    print(result["baseline_target"], result["candidate_target"])
    case = result["cases"][0]
    print(case["outcome"], case["baseline"]["output"], case["candidate"]["output"])
    assert case["outcome"] == "improved"
    assert db.get_component("returns")["current_version"] == published


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        compare_versions(SqliteDb(db_file=str(Path(directory) / "returns.db")))
