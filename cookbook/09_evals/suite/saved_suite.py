"""Run with python saved_suite.py. No provider credentials or server required."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS
from fastapi.testclient import TestClient


def lookup_order() -> str:
    """Check the delivery date for the sample order."""
    return "Order A42 arrives on Tuesday."


class OfflineModel(Model):
    """Call a local tool, then report its result through the normal agent loop."""

    def invoke(self, messages, **kwargs):
        if messages[-1].role == "tool":
            return ModelResponse(
                role="assistant",
                content=messages[-1].content,
                response_usage=MessageMetrics(),
            )
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": "order",
                    "type": "function",
                    "function": {"name": "lookup_order", "arguments": "{}"},
                }
            ],
            response_usage=MessageMetrics(),
        )

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response, **kwargs):
        return response


def main(directory: str) -> None:
    db = SqliteDb(db_file=str(Path(directory) / "suite.db"))
    agent = Agent(
        id="orders",
        model=OfflineModel(id="local", name="local", provider="local"),
        db=db,
        tools=[lookup_order],
        telemetry=False,
    )
    app = AgentOS(agents=[agent], db=db, telemetry=False).get_app()
    client = TestClient(app)

    definition = {
        "name": "Order support",
        "cases": [
            {
                "name": "delivery",
                "input": "When will my order arrive?",
                "expected_tool_calls": ["lookup_order"],
            }
        ],
    }
    saved = client.post("/saved-eval-suites", json=definition).raise_for_status().json()
    path = f"/saved-eval-suites/{saved['id']}"
    print("Saved suite revision", saved["revision"])

    target = {"agent_id": "orders", "revision": saved["revision"]}
    run = client.post(path + "/runs", json=target).raise_for_status().json()
    print(run["eval_data"]["summary"]["status"], run["eval_data"]["cases"][0]["output"])
    assert run["eval_data"]["summary"]["passed"] == 1

    # Replace the definition without losing the exact checks used in the first run.
    definition["cases"][0]["input"] = "When does order A42 arrive?"
    updated = (
        client.put(
            path, params={"expected_revision": saved["revision"]}, json=definition
        )
        .raise_for_status()
        .json()
    )
    original = client.get(f"/eval-runs/{run['id']}").raise_for_status().json()
    print("Current revision", updated["revision"])
    print("Run revision", original["eval_input"]["suite_revision"])
    snapshot = original["eval_input"]["suite_definition"]
    assert snapshot["cases"][0]["input"] == "When will my order arrive?"
    assert updated["revision"] == 2 and original["eval_input"]["suite_revision"] == 1
    db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(directory)
