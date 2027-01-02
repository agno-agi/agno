"""
Manage Docs Agent evals through Super Agent
===========================================

Run: .venv/bin/python cookbook/05_agent_os/29_manager/manager_evals.py

Script the model decisions offline. All eval requests go through Super Agent
and Platform Builder. With history and Studio version support installed the
same conversation also reviews a reader session and compares two drafts.
"""

import argparse
import json
import logging
import os
import secrets
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import jwt
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, Authorization, OSManager
from agno.os.routers.evals.schemas import EvalSuiteInput
from agno.registry import Registry
from agno.tools.company import CompanyTools
from agno.tools.studio import StudioTools
from fastapi.testclient import TestClient
from httpx import HTTPStatusError

HISTORY = hasattr(OSManager, "review_history")
STUDIO_VERSIONS = (
    hasattr(StudioTools, "copy_agent") and "version" in EvalSuiteInput.model_fields
)


CODE, STUDIO = "docs-agent", "docs-agent-studio"
KEY = secrets.token_hex(32)
GRANTS = [
    "teams:superagent:run",
    "agents:docs-agent:read",
    "agents:docs-agent:read-history",
    "agents:docs-agent:run",
    "agents:docs-agent-studio:run",
    "registry:read",  # Discover the two local guide tools.
    "components:write",
    "components:read",
    "evals:read",
    "evals:write",
    "tasks:write",
]
# The starting prompt has a deliberate bug: it routes all preferences to one guide.
OLD = (
    "Call exactly one guide on every turn, even for follow-ups. Answer briefly and cite it as [History] or [Memory]. "
    "Use history_guide for current chat history and all questions about preferences. "
    "Use memory_guide only for explicit requests about the memory API."
)
NEW = "Use persistent memory across sessions. For the current chat, use conversation history."


def headers(user, scopes):
    claims = dict(sub=user, aud="demo", scopes=scopes, exp=int(time.time()) + 600)
    return {"Authorization": "Bearer " + jwt.encode(claims, KEY, algorithm="HS256")}


def history_guide() -> str:
    """Consult the session history guide."""
    return "Include prior turns from this session. [History]"


def memory_guide() -> str:
    """Consult the guide to storing preferences across sessions."""
    return "Use persistent memory to recall preferences in new sessions. [Memory]"


def call(tool_name, **arguments):
    return ModelResponse(
        role="assistant",
        response_usage=MessageMetrics(),
        tool_calls=[
            {
                "id": uuid4().hex,
                "type": "function",
                "function": {"name": tool_name, "arguments": json.dumps(arguments)},
            }
        ],
    )


def answer(text):
    return ModelResponse(
        role="assistant", content=text, response_usage=MessageMetrics()
    )


class DocsModel(Model):
    """Only provider decisions are scripted. Tool calls, scoring, and storage are real."""

    def invoke(self, messages, **kwargs):
        if messages[-1].role == "tool":
            return answer(messages[-1].content)
        question = str(messages[-1].content)
        if "tomorrow" in question and "persistent memory" in str(messages[0].content):
            assert any(
                "preferences" in str(m.content) and m.role == "user"
                for m in messages[:-1]
            )
            return call("memory_guide")
        return call("history_guide")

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


class Reviewer(DocsModel):
    def invoke(self, messages, **kwargs):
        evidence = [json.loads(m.content) for m in messages if m.role == "tool"]
        if not evidence:
            return call("analyze_runs", component_id=CODE)
        if len(evidence) == 1:
            assert (
                evidence[0]["total_runs"] == 2 and evidence[0]["total_sessions"] == 1
            ), evidence
            return call("search_runs", component_id=CODE, query="tomorrow")
        if len(evidence) == 2:
            return call("read_run", run_id=evidence[1]["runs"][0]["run_id"])
        turns = evidence[2]["runs"]
        assert (
            len(turns) == 2
            and "tomorrow" in turns[-1]["input"]
            and "[History]" in turns[-1]["output"]
        ), turns
        assert turns[-1]["first_tool_names"] == ["history_guide"]
        return answer(
            json.dumps(
                [
                    {
                        "problem": "The follow-up about a new session only used history_guide.",
                        "basis": "observed",
                        "synthetic_example": "Will you remember my preferences if I start another chat?",
                    }
                ]
            )
        )


DEFINITION = {
    "name": "Preferences and history",
    "cases": [
        {
            "name": "setup",
            "input": "How do I recall preferences within a chat?",
            "conversation": "prefs",
            "expected_tool_calls": ["history_guide"],
        },
        {
            "name": "follow-up",
            "input": "And in another session tomorrow?",
            "conversation": "prefs",
            "expected_tool_calls": ["memory_guide"],
            "sources": ["memory.md"],
        },
        {
            "name": "control",
            "input": "Show earlier messages from this chat.",
            "expected_tool_calls": ["history_guide"],
        },
    ],
}


class Chat(Reviewer):
    def invoke(self, messages, **kwargs):
        tools = {f["function"]["name"] for f in kwargs.get("tools", [])}
        if "analyze_runs" in tools:
            return super().invoke(messages, **kwargs)
        if messages[-1].role == "user" and "Review last" in str(messages[-1].content):
            return call(
                "review_history",
                objective=str(messages[-1].content),
                component_type="agent",
                component_id=CODE,
            )
        if messages[-1].role == "tool":
            if "approved_findings" in str(messages[-1].content):
                findings = json.loads(messages[-1].content)
                return answer(findings["approved_findings"][0]["problem"])
            return answer(str(messages[-1].content))
        return call(
            "delegate_task_to_member",
            member_id="platform-builder",
            task=str(messages[-1].content),
        )


class Builder(DocsModel):
    """Use real tool results for every identifier, revision and verdict."""

    def invoke(self, messages, **kwargs):
        start = max(i for i, m in enumerate(messages) if m.role == "user")
        task = str(messages[start].content)
        results = [
            json.loads(m.content) for m in messages[start + 1 :] if m.role == "tool"
        ]
        if not results:
            return call("get_evals")
        if not results[-1]["ok"]:
            return answer(str(results[-1]))
        if not results[0]["suites"]:
            if len(results) == 1:
                return call("save_eval_suite", **DEFINITION)
            return answer(
                "Saved Preferences and history, revision "
                + str(results[-1]["revision"])
            )
        suite = results[0]["suites"][0]
        if len(results) == 1:
            return call("get_evals", suite_id=suite["id"])
        runs = results[1]["runs"]
        args = dict(suite_id=suite["id"], revision=suite["revision"])
        if "Compare" in task:
            before = next(r for r in runs if r["version"] == 1)
            after = next(r for r in runs if r["version"] == 2)
            if len(results) == 2:
                return call(
                    "get_evals", run_id=after["run_id"], compare_with=before["run_id"]
                )
            diff = results[-1]["comparison"]
            return answer(
                ", ".join(c["name"] + " " + c["outcome"] for c in diff["cases"])
            )
        if "Copy" in task or "Edit" in task:
            version = 1 if "Copy" in task else 2
            if len(results) == 2:
                if version == 1:
                    return call(
                        "copy_agent",
                        agent_id=CODE,
                        new_agent_id=STUDIO,
                        name="Docs Agent Studio",
                    )
                return call(
                    "edit_agent",
                    agent_id=STUDIO,
                    expected_version=1,
                    instructions=NEW,
                    publish=False,
                )
            if len(results) == 3:
                baseline = next(
                    r for r in runs if r["version"] == (None if version == 1 else 1)
                )
                return call(
                    "run_eval_suite",
                    **args,
                    agent_id=STUDIO,
                    version=version,
                    compare_with=baseline["run_id"],
                )
        elif len(results) == 2:
            return call("run_eval_suite", **args, agent_id=CODE)
        return answer(
            ", ".join(
                c["name"] + (" passed" if c["passed"] else " failed")
                for c in results[-1]["cases"]
            )
        )


def service(db, live=False):
    if live:
        from agno.models.openai import OpenAIResponses

        model = manager_model = OpenAIResponses(id="gpt-6.1-terra", store=False)
    else:
        model = DocsModel(id="offline-docs", name="Offline Docs", provider="local")
        manager_model = Chat(id="offline-chat", provider="local")
    docs = Agent(
        id=CODE,
        name="Docs Agent",
        model=model,
        db=db,
        tools=[history_guide, memory_guide],
        instructions=OLD,
        add_history_to_context=True,
        telemetry=False,
    )
    registry = Registry(
        agents=[docs], models=[model], dbs=[db], tools=[history_guide, memory_guide]
    )
    manager = OSManager(
        manage_evals=True,
        **({"review_history": True} if HISTORY else {}),
        access_docs=False,
        model=manager_model,
    )
    server = AgentOS(
        id="demo",
        registry=registry,
        db=db,
        agents=[docs],
        manager=manager,
        telemetry=False,
        goals=False,
        user_isolation=True,
        authorization=Authorization(
            verification_keys=[KEY], algorithm="HS256", audience="demo"
        ),
    )
    # Limit this demo to Backlog proposals. Nothing can accept or start a Task here.
    server.manager.tools = [
        *(server.manager.tools or []),
        CompanyTools(db, include_tools=["propose_company_task"]),
    ]
    if not live:
        builder = next(
            member
            for member in server.manager.members
            if member.id == "platform-builder"
        )
        builder.model = Builder(id="offline-builder", provider="local")
    return TestClient(server.get_app()), server, docs


def checked(response):
    assert response.is_success, (
        response.request.url,
        response.status_code,
        response.text[:900],
    )
    result = response.json()
    if result.get("status") not in (None, "COMPLETED"):
        raise RuntimeError(f"Run {result.get('status')}: {result.get('content')}")
    return result


def review_selection(preview, live):
    """Render the private batch outside the transcript. Enter selects nothing."""
    findings = preview["findings"]
    if not findings:
        if live:
            print("Private preview. No findings to share. Coverage may be incomplete.")
            print(json.dumps(preview.get("coverage", {})))
        return []
    if not live:
        # Only the scripted synthetic fixture takes this path.
        assert (
            len(findings) == 1
            and findings[0]["problem"]
            == "The follow-up about a new session only used history_guide."
        )
        return [0]
    print("Private preview. Only select findings safe for chat history and tools.")
    print(json.dumps(preview["coverage"]))
    for number, finding in enumerate(findings, 1):
        print(number, json.dumps(finding, ensure_ascii=True))
    while True:
        choice = input(
            "Share which findings? [all, numbers separated by spaces, Enter to discard] "
        ).strip()
        if choice.lower() == "all":
            return list(range(len(findings)))
        try:
            selected = list(dict.fromkeys(int(item) - 1 for item in choice.split()))
            if all(0 <= i < len(findings) for i in selected):
                return selected
        except ValueError:
            pass
        print("Select the numbers shown or press Enter to discard.")


def terminal_event(response):
    response.raise_for_status()
    for line in response.iter_lines():
        if not line.startswith("data:") or not line[5:].strip().startswith("{"):
            continue
        event = json.loads(line[5:])
        if event.get("event") in ("TeamRunCompleted", "TeamRunPaused"):
            return event
        if event.get("event") == "TeamRunError":
            break
    raise RuntimeError("Super Agent did not complete the turn.")


def chat_turn(client, message, live):
    path = "/teams/superagent/runs"
    url = path
    form = {"message": message, "session_id": "maintainer-chat", "stream": "true"}
    auth = headers("editor", GRANTS)
    for attempt in range(3):
        with client.stream("POST", url, data=form, headers=auth) as response:
            event = terminal_event(response)
        if event["event"] == "TeamRunCompleted":
            return event["content"]
        if attempt == 2:
            break
        requirements = event["requirements"]
        tool = requirements[0]["tool_execution"]
        if len(requirements) != 1:
            raise RuntimeError("Expected one approval request.")
        if tool.get("pause_source") == "eval_suite_edit":
            field = tool["user_input_schema"][0]
            if field["name"] != "approve_eval_edit":
                raise RuntimeError("Unexpected approval field.")
            print(field["description"])
            field["value"] = (
                live and input("Apply this revision? [y/N] ").strip().lower() == "y"
            )
        elif tool.get("pause_source") == "review_history":
            private_url = tool["url_requests"][0]["url"]
            if not private_url.startswith("/teams/superagent/history-reviews/"):
                raise RuntimeError("Unexpected preview URL.")
            preview = client.get(private_url, headers=auth)
            preview.raise_for_status()
            selected = review_selection(preview.json(), live)
            decision = client.post(
                private_url, json={"include": selected}, headers=auth
            )
            decision.raise_for_status()
            tool["confirmed"] = bool(selected)
        else:
            raise RuntimeError("Unexpected approval request.")
        url = f"{path}/{event['run_id']}/continue"
        form = {
            "session_id": event["session_id"],
            "requirements": json.dumps(requirements),
            "stream": "true",
        }
    raise RuntimeError("Unexpected additional pause.")


def main(folder, live=False):
    def database():
        if os.environ.get("DEMO_PG"):
            from agno.db.postgres import PostgresDb

            return PostgresDb(
                id="demo-db", db_url=os.environ["TEST_DB_URL"], db_schema=schema
            )
        return SqliteDb(id="demo-db", db_file=str(Path(folder) / "docs.sqlite"))

    schema = "demo_" + uuid4().hex[:12]
    client, server, original = service(database(), live)

    def ask(question):
        return checked(
            client.post(
                f"/agents/{CODE}/runs",
                data={
                    "message": question,
                    "stream": "false",
                    "session_id": "example-reader",
                },
                headers=headers("reader", ["agents:docs-agent:run"]),
            )
        )["content"]

    def chat(message):
        if not live:
            print("You     ", message)
        try:
            reply = chat_turn(client, message, live)
        except (RuntimeError, HTTPStatusError) as exc:
            if not live:
                raise
            print("Request failed", str(exc)[:200])
            return
        print("Super   ", reply)
        return reply

    # Keep one event loop for the lifetime of each model's async HTTP client.
    with ExitStack() as clients:
        clients.enter_context(client)
        print(
            "Docs Agent | Live models |"
            if live
            else "Docs Agent | Synthetic data and offline models |",
            "PostgreSQL" if os.environ.get("DEMO_PG") else "SQLite",
        )
        first = "How can my agent recall preferences during this chat?"
        print("Reader  ", first)
        print("Docs    ", ask(first))
        follow_up = "What if the reader starts a new session tomorrow?"
        print("Reader  ", follow_up)
        print("Docs    ", ask(follow_up))

        if live:
            print(
                "Ask Super Agent to save a synthetic eval and run it against docs-agent."
            )
            if HISTORY:
                print("Try asking what went wrong in recent Docs Agent conversations.")
            print(
                "Use /restart to reopen AgentOS with the same database, or /quit to exit. The local SQLite database is temporary."
            )
            try:
                while True:
                    message = input("You > ").strip()
                    if message == "/quit":
                        break
                    if message == "/restart":
                        clients.close()
                        client, server, original = service(database(), live=True)
                        clients.enter_context(client)
                        print("Restarted AgentOS with the same database.")
                        continue
                    if message:
                        chat(message)
            except (EOFError, KeyboardInterrupt):
                pass
            return

        if HISTORY:
            assert "new session" in chat(
                "Review last week's Docs Agent conversations. What went wrong?"
            )
        assert "revision 1" in chat(
            "Save a synthetic eval for preferences across sessions. Include a same-session control."
        )
    db = database()
    client, server, original = service(db)
    with client:
        print("Restarted AgentOS. Looking up the saved suite in chat.")
        baseline = chat("Run Preferences and history against Docs Agent.")
        assert "follow-up failed" in baseline and "control passed" in baseline
        if STUDIO_VERSIONS:
            first_draft = chat(
                "Copy Docs Agent into Studio and test draft v1 against the baseline."
            )
            assert first_draft == baseline
            second_draft = chat(
                "Edit v2 to use persistent memory across sessions and test it against v1. Keep it in draft."
            )
            assert (
                "follow-up passed" in second_draft and "control passed" in second_draft
            )
            comparison = chat("Compare v1 and v2 for me.")
            assert (
                "follow-up improved" in comparison and "control unchanged" in comparison
            )
            assert db.get_current_config(STUDIO) is None
            assert original.instructions == OLD and "[History]" in ask(follow_up)
            print("Both versions remain drafts. Readers still use the original.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Try saved evals through Super Agent.")
    parser.add_argument(
        "--chat",
        action="store_true",
        help="Use live OpenAI models for the reader examples and interactive chat. Provider charges apply.",
    )
    args = parser.parse_args()
    if args.chat and not os.getenv("OPENAI_API_KEY"):
        parser.error("--chat requires OPENAI_API_KEY")
    if not args.chat:
        logging.disable(logging.CRITICAL)
    with TemporaryDirectory() as folder:
        main(folder, live=args.chat)
