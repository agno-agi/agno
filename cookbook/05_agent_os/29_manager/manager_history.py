"""Review reader questions in a private Super Agent request.

Run locally with no model credentials. The scripted model chooses the three
review tools, then builds its answer from their actual results.
"""

import json
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import jwt
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, Authorization, OSManager
from agno.session import AgentSession
from fastapi.testclient import TestClient


class OfflineReviewer(Model):
    def invoke(self, messages, **kwargs):
        results = [json.loads(m.content) for m in messages if m.role == "tool"]
        if not results:
            name, arguments = "analyze_runs", {"group_by": "question"}
        elif len(results) == 1:
            name, arguments = "search_runs", {"query": results[0]["groups"][0]["group"]}
        elif len(results) == 2:
            name, arguments = "read_run", {"run_id": results[1]["runs"][0]["run_id"]}
        else:
            question = results[0]["groups"][0]
            turn = results[2]["runs"][0]
            finding = (
                "The answer omitted the return window."
                if turn["output"] == "Visit the returns page."
                else "Verify the return window."
            )
            return ModelResponse(
                role="assistant",
                content=(
                    f"Over the last week, {question['sessions']} conversations asked about returns. "
                    f"I inspected run {turn['run_id']}. {finding} "
                    "Check the published policy before proposing a change."
                ),
                response_usage=MessageMetrics(),
            )
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": name,
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(arguments)},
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

    def _parse_provider_response_delta(self, response):
        return response


def review(db: SqliteDb) -> str:
    now = int(time.time())
    for reader in ("reader-one", "reader-two"):
        db.upsert_session(
            AgentSession(
                session_id=reader,
                user_id=reader,
                agent_id="support",
                created_at=now,
                updated_at=now,
            )
        )
        db.upsert_run(
            {
                "run_id": f"return-{reader}",
                "agent_id": "support",
                "input": {"input_content": "When can I return a purchase?"},
                "content": "Visit the returns page.",
                "status": "COMPLETED",
                "created_at": now,
            },
            session_id=reader,
            user_id=reader,
            run_index=0,
        )

    # Use your normal identity provider in a deployment. This key lives for one example.
    secret = secrets.token_hex(32)
    token = jwt.encode(
        {
            "aud": "store",
            "sub": "maintainer",
            "exp": now + 300,
            "scopes": [
                "teams:superagent:run",
                "agents:support:read",
                "agents:support:read_history",
            ],
        },
        secret,
        algorithm="HS256",
    )
    model = OfflineReviewer(id="offline", provider="demo")
    app = AgentOS(
        id="store",
        db=db,
        agents=[Agent(id="support", model=model)],
        manager=OSManager(model=model, history_review=True, access_docs=False),
        user_isolation=True,
        authorization=Authorization(
            verification_keys=[secret], algorithm="HS256", audience="store"
        ),
        goals=False,
        telemetry=False,
    )
    with TestClient(app.get_app()) as client:
        response = client.post(
            "/teams/superagent/runs",
            headers={"Authorization": f"Bearer {token}"},
            data={
                "message": "Which question did readers repeat this week? Inspect one answer.",
                "history_review": "true",
                "stream": "false",
            },
        )
        response.raise_for_status()
        return response.json()["content"]


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        print(review(SqliteDb(db_file=str(Path(directory) / "history.db"))))
