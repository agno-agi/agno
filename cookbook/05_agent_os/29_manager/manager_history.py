"""Stream a Docs Agent investigation and release one batch into the same chat.

The default test scripts the maintainer's choice using known synthetic data.
Run with --interactive to review the batch yourself. No provider calls.
"""

import argparse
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
from agno.tools.company import CompanyTools
from fastapi.testclient import TestClient

GAP = "The Docs Agent sends readers to the homepage for PostgreSQL session persistence."


def answer(text):
    return ModelResponse(
        role="assistant", content=text, response_usage=MessageMetrics()
    )


def call(name, **args):
    return ModelResponse(
        role="assistant",
        tool_calls=[
            {
                "id": name,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ],
        response_usage=MessageMetrics(),
    )


class OfflineModel(Model):
    def invoke(self, messages, **kwargs):
        names = {t["function"]["name"] for t in kwargs.get("tools") or []}
        results = [m.content for m in messages if m.role == "tool"]
        if "analyze_runs" in names:
            if not results:
                return call("analyze_runs", group_by="question")
            group = json.loads(results[0])["groups"][0]
            if len(results) == 1:
                return call("search_runs", query=group["group"])
            first = json.loads(results[1])["runs"][0]
            if len(results) == 2:
                return call("read_run", run_id=first["run_id"])
            turn = json.loads(results[2])["runs"][0]
            assert turn["output"] == "Visit the homepage."
            return answer(
                json.dumps(
                    [
                        {
                            "problem": GAP,
                            "basis": "observed",
                            "frequency": f"{group['sessions']} conversations, one answer checked.",
                            "synthetic_example": "How can I store sessions in PostgreSQL?",
                            "recommendation": "Check the persistence guide.",
                        }
                    ]
                )
            )
        if not results:
            return call(
                "review_history",
                objective="Identify gaps in Docs Agent answers.",
                component_type="agent",
                component_id="docs-agent",
            )
        if "approved_findings" not in results[0]:
            return answer("No findings shared. No Task proposed.")
        if len(results) == 1:
            finding = json.loads(results[0])["approved_findings"][0]
            return call(
                "propose_company_task",
                goal_id=None,
                title="Check the session persistence guide",
                brief=finding["problem"],
            )
        task = json.loads(results[1])
        assert task["status"] == "backlog"
        return answer(
            f"Backlog proposal — {task['title']}. Suggested eval — ask how to persist sessions in PostgreSQL and check for a specific guide."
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


def stream(client, path, **form):
    with client.stream("POST", path, data=form) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data:"):
                event = json.loads(line[5:])
                if event["event"] in ("TeamRunPaused", "TeamRunCompleted"):
                    return event
    raise RuntimeError("No pause or completion received.")


def review(db: SqliteDb, interactive=False) -> str:
    now = int(time.time())
    # Fixture only. In production AgentOS derives the origin from PublicSurface admission.
    for i in range(3):
        sid = f"synthetic-{i}"
        db.upsert_session(
            AgentSession(
                session_id=sid,
                user_id=sid,
                agent_id="docs-agent",
                created_at=now,
                updated_at=now,
            )
        )
        db.upsert_run(
            {
                "run_id": sid,
                "agent_id": "docs-agent",
                "created_at": now,
                "origin": "public" if i < 2 else "private",
                "input": {"input_content": "How do I persist sessions in PostgreSQL?"},
                "content": "Visit the homepage.",
                "status": "COMPLETED",
            },
            session_id=sid,
            user_id=sid,
            run_index=0,
        )

    secret = secrets.token_hex(32)
    token = jwt.encode(
        {
            "aud": "demo",
            "sub": "maintainer",
            "exp": now + 300,
            "scopes": [
                "teams:superagent:run",
                "agents:docs-agent:read",
                "agents:docs-agent:read-history",
                "tasks:write",
            ],
        },
        secret,
        algorithm="HS256",
    )
    model = OfflineModel(id="offline", provider="demo")
    server = AgentOS(
        id="demo",
        db=db,
        agents=[Agent(id="docs-agent", model=model)],
        manager=OSManager(model=model, review_history="public", access_docs=False),
        user_isolation=True,
        authorization=Authorization(
            verification_keys=[secret], algorithm="HS256", audience="demo"
        ),
        goals=False,
        telemetry=False,
    )
    # Expose just the ordinary proposal tool in this standalone demo.
    server.manager.tools = [
        *(server.manager.tools or []),
        CompanyTools(db, include_tools=["propose_company_task"]),
    ]
    with TestClient(
        server.get_app(), headers={"Authorization": f"Bearer {token}"}
    ) as client:
        path = "/teams/superagent/runs"
        turn = stream(
            client,
            path,
            message="Review last week's Docs Agent conversations and propose a Task and an eval.",
        )
        requirements = turn["requirements"]
        tool = requirements[0]["tool_execution"]
        url = tool["url_requests"][0]["url"]
        # A client renders this as untrusted plain text outside the transcript.
        preview = client.get(url)
        preview.raise_for_status()
        batch = preview.json()
        print(json.dumps(batch, indent=2))
        assert batch["coverage"]["inspected_runs"] == 2
        assert batch["findings"][0]["problem"] == GAP
        choice = input("Approve this batch? [y/N] ") if interactive else "y"
        selected = [0] if choice.lower() == "y" else []
        client.post(url, json={"include": selected}).raise_for_status()
        tool["confirmed"] = bool(selected)
        result = stream(
            client,
            path + "/" + turn["run_id"] + "/continue",
            session_id=turn["session_id"],
            requirements=json.dumps(requirements),
        )
        return result["content"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--interactive", action="store_true")
    with TemporaryDirectory() as directory:
        print(
            review(
                SqliteDb(db_file=str(Path(directory) / "history.db")),
                parser.parse_args().interactive,
            )
        )
