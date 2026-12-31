"""Discovery and validation of request-scoped AgentFactory input."""

from unittest.mock import Mock

from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from agno.agent import AgentFactory
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS


class ResearchInput(BaseModel):
    persona: str
    depth: int = Field(ge=1, le=5)


def test_factory_exposes_constraints_and_rejects_invalid_input_before_construction(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "factory.db"))
    build = Mock(side_effect=AssertionError("Invalid input reached the factory"))
    factory = AgentFactory(id="research", db=db, factory=build, input_schema=ResearchInput)
    os = AgentOS(agents=[factory], telemetry=False)
    try:
        with TestClient(os.get_app()) as client:
            response = client.get("/agents")
            assert response.status_code == 200
            agent = next(item for item in response.json() if item["id"] == "research")
            properties = agent["factory_input_schema"]["properties"]
            assert set(properties) == {"persona", "depth"}
            assert properties["depth"]["maximum"] == 5

            response = client.post(
                "/agents/research/runs",
                data={
                    "message": "Review the plan",
                    "factory_input": '{"persona":"skeptic","depth":99}',
                    "stream": "false",
                },
            )
            assert response.status_code == 400
            assert "factory_input validation failed" in response.json()["detail"]
            build.assert_not_called()
    finally:
        db.close()
