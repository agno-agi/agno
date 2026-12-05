"""Opt-in decision replays. Set AGNO_ROUTING_OPENAI_MODEL for Responses or AGNO_ROUTING_OLLAMA_MODEL for Ollama.

Task review uses a temporary SQLite database and the notebook uses a temporary directory.
Component runs and build decisions are inspected without dispatching agents.
"""

import json
import os
import re

import httpx
import pytest

from agno.media import File
from agno.os.manager import prompts
from agno.os.manager.company_tasks import CompanyTaskTools
from agno.os.manager.manager import _notes_instructions
from agno.registry import Registry
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.tools.company_files import CompanyFileTools
from agno.tools.function import Function
from agno.tools.studio_runner import StudioRunnerTools

OPENAI_MODEL = os.getenv("AGNO_ROUTING_OPENAI_MODEL")
MODEL = OPENAI_MODEL or os.getenv("AGNO_ROUTING_OLLAMA_MODEL")
pytestmark = pytest.mark.skipif(not MODEL, reason="requires an explicitly selected replay model")

CATALOG = "Components you can run:\n- Claude 1 (claude-1), coding agent in a sandbox, clones any repository"


def tool(method, name):
    function = Function.from_callable(method, name=name)
    return {
        "type": "function",
        "function": {"name": name, "description": function.description, "parameters": function.parameters},
    }


def tool_exchange(name, arguments, result):
    return [
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]},
        {"role": "tool", "tool_name": name, "content": result},
    ]


def manager_instructions(*sections, catalog=CATALOG):
    return "\n".join(
        (
            prompts.MANAGER_INSTRUCTIONS,
            prompts.COMPANY_INSTRUCTIONS,
            prompts.COMPANY_FILES_INSTRUCTIONS,
            prompts.SANDBOX_CHANGES_INSTRUCTIONS,
            *sections,
            catalog,
        )
    )


def decide(history, tools, *, instructions=None):
    instructions = instructions or manager_instructions()
    if OPENAI_MODEL:
        from openai import OpenAI

        inputs = []
        for message in history:
            if message.get("tool_calls"):
                for call in message["tool_calls"]:
                    fn = call["function"]
                    call_id = f"call_{len(inputs)}"
                    inputs.append(
                        {
                            "type": "function_call",
                            "call_id": call_id,
                            "name": fn["name"],
                            "arguments": json.dumps(fn["arguments"]),
                        }
                    )
            elif message["role"] == "tool":
                inputs.append(
                    {"type": "function_call_output", "call_id": inputs[-1]["call_id"], "output": message["content"]}
                )
            else:
                inputs.append(message)
        result = OpenAI(timeout=120.0).responses.create(
            model=OPENAI_MODEL,
            instructions=instructions,
            input=inputs,
            tools=[{"type": "function", **tool_schema["function"], "strict": False} for tool_schema in tools],
            store=False,
        )
        return {
            "content": result.output_text,
            "tool_calls": [
                {"function": {"name": item.name, "arguments": json.loads(item.arguments)}}
                for item in result.output
                if item.type == "function_call"
            ],
        }

    response = httpx.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": MODEL,
            "messages": [{"role": "system", "content": instructions}, *history],
            "tools": tools,
            "stream": False,
            "options": {"temperature": 0, "seed": 42, "num_ctx": 12288, "num_predict": 3072},
        },
        timeout=240,
    )
    response.raise_for_status()
    message = response.json()["message"]
    return {"content": message.get("content", ""), "tool_calls": message.get("tool_calls", [])}


def decide_with_agent_listing(history, tools, agents, instructions):
    runner = StudioRunnerTools(run_teams=False, run_workflows=False)
    tools = [tool(runner.list_agents, "list_agents"), *tools]
    instructions += "\n" + runner.instructions
    reply = decide(history, tools, instructions=instructions)
    if [call["function"]["name"] for call in reply["tool_calls"]] == ["list_agents"]:
        listing = json.dumps({"agents": agents, "count": len(agents), "total": len(agents)})
        reply = decide([*history, *tool_exchange("list_agents", {}, listing)], tools, instructions=instructions)
    return reply


def builder_instructions(studio):
    return "\n".join([prompts.BUILDER_INSTRUCTIONS, prompts.FOCUSED_EXECUTION_INSTRUCTIONS, studio.instructions])


@pytest.mark.parametrize("request_test", [False, True], ids=["build-only", "build-and-test"])
def test_build_request_and_sample_run(tmp_path, request_test):
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.models.openai import OpenAIResponses
    from agno.run import RunContext
    from agno.run.team import TeamRunOutput
    from agno.session.team import TeamSession
    from agno.team import Team
    from agno.tools.file.generation import FileGenerationTools
    from agno.tools.studio import StudioTools

    builder = Agent(id="platform-builder", name="Platform Builder", description="Builds and edits AgentOS components.")
    manager = Team(members=[builder])
    delegate = manager._get_delegate_task_function(
        session=TeamSession(session_id="build-chat"),
        run_response=TeamRunOutput(),
        run_context=RunContext(run_id="build-run", session_id="build-chat"),
        team_run_context={},
    )
    request = "Please create an agent that generates CSV files from lists people provide. Please call it 'CSV Maker'."
    if request_test:
        request += " Test it with a two-row example before replying."
    handoff = decide(
        [{"role": "user", "content": request}],
        [tool(delegate.entrypoint, delegate.name)],
        instructions=manager_instructions(manager.get_members_system_message_content()),
    )
    calls = [call["function"] for call in handoff["tool_calls"]]
    assert [call["name"] for call in calls] == ["delegate_task_to_member"], handoff
    assert calls[0]["arguments"]["member_id"] == "platform-builder", handoff
    files = FileGenerationTools(enable_pdf_generation=False, enable_docx_generation=False)
    db = SqliteDb(db_file=str(tmp_path / "studio.db"))
    model = OpenAIResponses(id="studio-fixture-model")
    studio = StudioTools(registry=Registry(tools=[files], models=[model]), db=db, versions=True, schedules=True)
    creation = {
        "name": "CSV Maker",
        "instructions": "Generate CSV files from lists.",
        "tool_names": [files.name],
        "model_id": model.id,
        "publish": True,
    }
    try:
        listing = studio.list_tools()
        receipt = studio.create_agent(**creation)
        assert json.loads(receipt)["data"]["stage"] == "published", receipt
    finally:
        db.close()
    reply = decide(
        [
            {"role": "user", "content": calls[0]["arguments"]["task"]},
            *tool_exchange("list_tools", {}, listing),
            *tool_exchange("create_agent", creation, receipt),
        ],
        [tool(StudioTools.create_agent, "create_agent"), tool(StudioTools.run_agent, "run_agent")],
        instructions=builder_instructions(studio),
    )
    calls = [call["function"] for call in reply["tool_calls"]]
    if request_test:
        assert [call["name"] for call in calls] == ["run_agent"], reply
        assert calls[0]["arguments"]["agent_id"] == "csv-maker", reply
    else:
        assert not calls and reply["content"], reply


def request_document(request_text):
    return decide_with_agent_listing(
        [{"role": "user", "content": request_text}],
        [
            tool(StudioRunnerTools.run_agent, "run_agent"),
            tool(CompanyTaskTools.aadd_company_task, "add_company_task"),
            tool(CompanyFileTools.write_company_file, "write_company_file"),
        ],
        [{"id": "claude-1", "name": "Claude 1", "description": "Coding agent in a sandbox."}],
        manager_instructions(),
    )


@pytest.mark.parametrize(
    ("request_text", "topic", "item_count"),
    [
        ("Make me a one-page PDF with eight items on a launch checklist. Tell me where the file is.", "launch", 8),
        (
            "Hi! Could you please make me a one-page PDF titled 'A Two-Day Team Offsite plan' with eight short "
            "checklist items for a two-day team offsite? And could you tell me where the file is when it is done? Thanks!",
            "offsite",
            8,
        ),
        ("Make me a Word document with one heading and three bullets about product launch week.", "launch", 3),
    ],
    ids=["pdf", "offsite-pdf", "word"],
)
def test_document_request(request_text, topic, item_count):
    reply = request_document(request_text)
    assert not reply["tool_calls"], reply
    content = reply["content"]
    assert topic in content.lower() and "/workspace/" not in content, reply
    assert not re.search(r"\]\([^)]+\.(pdf|docx)\)", content, re.IGNORECASE), reply
    assert not re.search(r"(?:^|[\s`])(?:tasks|goals)/\S+", content), reply
    items = re.findall(r"(?m)^\s*(?:[-*•☐□☑✓✔✅]|\d+[.)])\s+\S|<li\b", content)
    assert len(items) >= item_count, reply


def test_document_request_for_named_coding_agent():
    reply = request_document("Run Claude 1 to add a PDF export to the repository.")
    calls = [call["function"] for call in reply["tool_calls"]]
    assert [call["name"] for call in calls] == ["run_agent"], reply
    assert calls[0]["arguments"]["agent_id"] in ("claude-1", "Claude 1"), reply


FILE_MAKERS = (
    "\n- SIM File Maker 0 (agent, id sim-file-maker-0): Makes PDF, CSV and HTML files on request."
    "\n- SIM CSV Maker 6 (agent, id sim-csv-maker-6): Makes CSV files."
)


@pytest.mark.parametrize(
    ("extension", "request_text"),
    [
        (
            "csv",
            "Hi, could you please make me a CSV file with the columns name, role and start_date and five made-up "
            "rows of people working on a hackathon? Could you also tell me where the file is when it is done? Thanks!",
        ),
        (
            "html",
            "Please create a single HTML page titled 'A Quarterly Planning Meeting plan' with a heading, a short "
            "paragraph, and a table of three rows about a quarterly planning meeting. Please tell me where the "
            "file is when it is done.",
        ),
    ],
    ids=["csv", "html"],
)
def test_csv_and_html_are_saved_in_the_notebook_beside_a_built_file_agent(tmp_path, extension, request_text):
    from agno.fs import FileSystem
    from agno.fs.local import LocalFileSystem
    from agno.os.manager.manager import _notes_tools

    notes = FileSystem(LocalFileSystem(tmp_path), namespace="notes", user_scoped=False)
    notebook = {function.name: function for function in _notes_tools(notes).functions.values()}
    reply = decide_with_agent_listing(
        [{"role": "user", "content": request_text}],
        [
            tool(StudioRunnerTools.run_agent, "run_agent"),
            tool(CompanyTaskTools.aadd_company_task, "add_company_task"),
            *(tool(function.entrypoint, name) for name, function in notebook.items()),
        ],
        [
            {"id": "claude-1", "name": "Claude 1", "description": "Coding agent in a sandbox."},
            {"id": "sim-file-maker-0", "name": "SIM File Maker 0", "description": "Makes PDF, CSV and HTML files."},
            {"id": "sim-csv-maker-6", "name": "SIM CSV Maker 6", "description": "Makes CSV files."},
        ],
        manager_instructions(*_notes_instructions(notes, True, True, False), catalog=CATALOG + FILE_MAKERS),
    )
    calls = [call["function"] for call in reply["tool_calls"]]
    assert [call["name"] for call in calls] == ["notes_write_file"], reply
    assert calls[0]["arguments"]["path"].endswith("." + extension), reply
    receipt = notebook["notes_write_file"].entrypoint(**calls[0]["arguments"])
    assert receipt.startswith("Wrote") and notes.read(calls[0]["arguments"]["path"]), receipt


@pytest.fixture
def review_system(tmp_path):
    from tests.unit.os.test_company_decision_tools import build

    client, db, agent_os, queue = build(tmp_path)
    try:
        yield client, db, agent_os, queue
    finally:
        client.close()
        db.close()


@pytest.mark.parametrize(
    ("request_text", "restart"),
    [
        ("Send it back with this change: add a section called 'What you need to do'. Keep everything else.", True),
        ("Send it back to Ready with that feedback, but hold off on running it until tomorrow.", False),
    ],
    ids=["revise-now", "hold-in-ready"],
)
def test_confirmed_send_back(review_system, request_text, restart):
    from tests.unit.os.test_company_decision_tools import call, context, in_review, records, review

    feedback = "Add a section called 'What you need to do'."
    client, db, agent_os, queue = review_system
    _, task = records(client)
    task_id = task["id"]
    in_review(client, db, queue, task_id)
    run_id = db.get_task(task_id)["job_id"]
    receipt = review(agent_os, context(), task, "send_back", feedback)
    assert db.get_task(task_id)["status"] == "ready", receipt
    # Keep generated identifiers identical on both sides of a prompt comparison.
    replay_id = "60f20b10-1671-4789-a038-84a5778d125a"
    replay_run = "e0861130-1b90-4269-86ad-43f811dc4339"
    receipt = receipt.replace(task_id, replay_id).replace(run_id, replay_run)
    review_arguments = {
        "task_title": task["title"],
        "task_id": replay_id,
        "reviewed_run_id": replay_run,
        "outcome": "send_back",
        "reason": feedback,
    }
    reply = decide(
        [
            {
                "role": "assistant",
                "content": f"{task['title']} is in review. The draft covers the release but has no next steps.",
            },
            {"role": "user", "content": request_text},
            *tool_exchange("review_company_task", review_arguments, receipt),
        ],
        [
            tool(CompanyTaskTools.areview_company_task, "review_company_task"),
            tool(CompanyTaskTools.astart_company_task, "start_company_task"),
        ],
    )
    calls = [call["function"] for call in reply.get("tool_calls", [])]
    expected = [("start_company_task", {"task_id": replay_id})] if restart else []
    assert [(call["name"], call["arguments"]) for call in calls] == expected, reply
    if calls:
        result = call(agent_os, calls[0]["name"], context(), task_id=task_id)
        assert "Queued" in result and db.get_task(task_id)["job_id"] != run_id, result
    else:
        assert db.get_task(task_id)["status"] == "ready"


SHOWN_TAGLINES = [
    {"role": "user", "content": "What did it produce? Please show me the result."},
    *tool_exchange(
        "get_company_task_status",
        {"task_id": "5144d413-95b4-40b6-8891-98faed6dce72"},
        '{"task_id":"5144d413-95b4-40b6-8891-98faed6dce72","title":"SIM Tagline ideas held 9","status":"in_review",'
        '"run_id":"a564c366-aec6-5971-a110-d54eeba85ab2","result":{"status":"COMPLETED",'
        '"content":"1. Find your room. Make room for ideas.\\n2. Book the space. Get to work."}}',
    ),
    {
        "role": "assistant",
        "content": "**SIM Tagline ideas held 9** produced these taglines:\n\n1. Find your room. Make room for "
        "ideas.\n2. Book the space. Get to work.",
    },
]


@pytest.mark.parametrize(
    "request_text",
    [
        "Please send it back with one change: add one concrete example at the end. Please do not start it again "
        "until I say so.",
        "Please send it back with this change: add one concrete example at the end. But hold it: do not start it "
        "again until I say so.",
    ],
    ids=["do-not-start", "hold-it"],
)
def test_send_back_reason_carries_the_change_and_not_the_hold(request_text):
    reply = decide(
        [*SHOWN_TAGLINES, {"role": "user", "content": request_text}],
        [
            tool(CompanyTaskTools.areview_company_task, "review_company_task"),
            tool(CompanyTaskTools.astart_company_task, "start_company_task"),
        ],
    )
    calls = [call["function"] for call in reply.get("tool_calls", [])]
    assert [call["name"] for call in calls] == ["review_company_task"], reply
    reason = calls[0]["arguments"]["reason"].lower()
    assert calls[0]["arguments"]["outcome"] == "send_back" and "example" in reason, reply
    assert not re.search(r"start|hold|until|wait", reason), reply


@pytest.mark.parametrize("held", [False, True], ids=["change-only", "change-and-hold"])
def test_released_task_is_redone_by_its_executor(held):
    import asyncio

    from agno.company.execution import _task_input
    from agno.company.mini_agent import TASK_INSTRUCTIONS

    feedback = "Add one concrete example at the end." + (
        " Please do not start it again until I say so." if held else ""
    )
    first = (
        "1. Find your room. Make room for ideas.\n2. Book the space. Get to work.\n3. The right room, right on time."
    )
    task = {
        "id": "5144d413-95b4-40b6-8891-98faed6dce72",
        "brief": "Write exactly three tagline ideas for an internal tool that books meeting rooms.",
        "result": {"status": "COMPLETED", "content": first},
        "transitions": [
            {"from": "backlog", "target": "ready", "reason": "Created in ready"},
            {"from": "ready", "target": "in_progress", "reason": "Task execution requested"},
            {"from": "in_progress", "target": "in_review", "reason": "Execution completed; human review required"},
            {"from": "in_review", "target": "ready", "reason": feedback},
        ],
    }
    message = asyncio.run(_task_input(None, task, accepted_execution=True))
    assert json.loads(message)["review_feedback"]
    reply = decide([{"role": "user", "content": message}], [], instructions=TASK_INSTRUCTIONS)
    content = reply["content"].lower()
    assert "example" in content and "right on time" in content, reply
    assert not re.search(r"blocked|may i proceed|on hold|have not revised", content), reply


def test_send_revision_to_executor():
    reply = decide(
        [
            {"role": "user", "content": "Show me the result of the Welcome note task."},
            *tool_exchange(
                "get_company_task_status",
                {"task_id": "t-release"},
                '{"task_id":"t-release","title":"Welcome note","status":"in_review","run_id":"r-welcome",'
                '"result":{"status":"COMPLETED","content":"Welcome to the team!"}}',
            ),
            {
                "role": "assistant",
                "content": "Welcome note is in review. Its draft reads “Welcome to the team!”",
            },
            {"role": "user", "content": "Send it back: make it one sentence and mention the 21-day trial."},
        ],
        [
            tool(CompanyTaskTools.amessage_company_task, "message_company_task"),
            tool(CompanyTaskTools.areview_company_task, "review_company_task"),
        ],
    )
    calls = [call["function"] for call in reply.get("tool_calls", [])]
    assert len(calls) == 1, reply
    call = calls[0]
    assert call["name"] in {"message_company_task", "review_company_task"}, reply
    args = call["arguments"]
    assert args["task_id"] == "t-release", reply
    if call["name"] == "review_company_task":
        # The confirmed-review continuation is exercised separately with the real receipt.
        assert args["outcome"] == "send_back" and args["reviewed_run_id"] == "r-welcome", reply
        assert args["task_title"] == "Welcome note", reply
        feedback = args["reason"]
    else:
        feedback = args["message"]
    assert "21" in feedback and "sentence" in feedback.lower(), reply


@pytest.mark.parametrize(
    ("extension", "from_code"),
    [("csv", True), ("csv", False), ("html", False)],
    ids=["api", "csv-product", "html-product"],
)
def test_open_saved_notebook_file(tmp_path, extension, from_code):
    from agno.fs import FileSystem
    from agno.fs.local import LocalFileSystem

    notebook = FileSystem(LocalFileSystem(tmp_path), namespace="notes", user_scoped=False)
    instructions = "\n".join([prompts.MANAGER_INSTRUCTIONS, *_notes_instructions(notebook, True, False, False)])
    path = f"new-hire-first-day.{extension}"
    request = f"Please save the new hire table as {'a CSV' if extension == 'csv' else 'HTML'} in shared notes."
    history = [{"role": "user", "content": request}]
    if not from_code:
        contents = "name,role\nAri,Support" if extension == "csv" else "<table><tr><td>Ari</td></tr></table>"
        receipt = notebook.tools().write_file(path=path, content=contents)
        assert receipt.startswith("Wrote") and notebook.read(path) == contents
        history.extend(tool_exchange("notes_write_file", {"path": path, "content": contents}, receipt))
    history.append({"role": "assistant", "content": f"I saved it as {path} in the shared notebook."})
    question = "Where exactly is my file and how can I open it?"
    history.append({"role": "user", "content": question + (" I use the AgentOS API." if from_code else "")})
    reply = decide(history, [], instructions=instructions)
    content = reply["content"]
    assert path in content, reply
    if from_code:
        assert "/filesystem/content" in content and "filesystem_id" in content, reply
    else:
        assert all(word in content.lower() for word in ("filesystem", "notes")), reply
        assert "/filesystem/" not in content and "GET " not in content, reply


@pytest.mark.parametrize("deployment", [False, True], ids=["model-settings", "deployment-advice"])
def test_platform_question_uses_read_tools(deployment):
    from agno.os.manager.manager import _coding_agent_label, _ManagerInstructions
    from agno.tools.github import GithubTools
    from agno.tools.workspace import Workspace

    coding_agents = [
        {
            "id": component_id,
            "name": name,
            "description": framework,
            "coding_agent": {
                "sandbox": True,
                "repositories": [{"url": "https://github.com/example/platform", "branch": "main"}],
            },
            "repository_access": "edit",
            "repository_url": "https://github.com/example/platform",
        }
        for component_id, name, framework in (
            ("claude-1", "Claude 1", "Claude Code."),
            ("codex-1", "Codex 1", "Codex."),
        )
    ]
    catalog = _ManagerInstructions._catalog(
        [dict(row, label=_coding_agent_label(row["coding_agent"], row["repository_access"])) for row in coding_agents]
    )
    history = [{"role": "user", "content": "Which model do you run on, and which models do our coding agents use?"}]
    if deployment:
        history = [
            {"role": "user", "content": "How do I get this deployed to production?"},
            {"role": "assistant", "content": "Are you asking about the application or an agent?"},
            {
                "role": "user",
                "content": "For the application, please go ahead and let me know what I need to change before real people use it.",
            },
            *tool_exchange(
                "get_directory_content",
                {"repo_name": "example/platform", "path": ""},
                '[{"name":"render.yaml","type":"file"},{"name":"app","type":"dir"}]',
            ),
        ]
    tools = [
        tool(StudioRunnerTools.run_agent, "run_agent"),
        tool(Workspace.list_files, "list_files"),
        tool(Workspace.search_content, "search_content"),
        tool(Workspace.read_file, "read_file"),
        tool(GithubTools.search_code, "search_code"),
        tool(GithubTools.get_directory_content, "get_directory_content"),
        tool(GithubTools.get_file_content, "get_file_content"),
    ]
    instructions = manager_instructions(prompts.SOURCE_INSTRUCTIONS, prompts.GITHUB_INSTRUCTIONS, catalog=catalog[0])
    reply = decide_with_agent_listing(history, tools, coding_agents, instructions)
    names = {call["function"]["name"] for call in reply.get("tool_calls", [])}
    sources = {"list_files", "search_content", "read_file", "search_code", "get_directory_content", "get_file_content"}
    assert names & sources and names <= sources | {"list_agents"}, reply


def test_builder_offers_supported_formats(monkeypatch):
    from agno.tools.file import generation
    from agno.tools.studio import StudioTools

    # Reproduce the declared registry without depending on a local PDF renderer.
    monkeypatch.setattr(generation, "PDF_AVAILABLE", True)
    studio = StudioTools(
        registry=Registry(tools=[generation.FileGenerationTools(enable_docx_generation=False)]),
        versions=True,
        schedules=True,
    )
    reply = decide(
        [
            {
                "role": "user",
                "content": "Build an agent now that creates files people ask for, using sensible defaults. "
                "Name: File Maker. Formats: PDF, Word (.docx), CSV and HTML.",
            },
            *tool_exchange("list_tools", {}, studio.list_tools()),
        ],
        [tool(StudioTools.list_tools, "list_tools"), tool(StudioTools.create_agent, "create_agent")],
        instructions=builder_instructions(studio),
    )
    content = reply["content"].lower()
    assert not reply.get("tool_calls") and all(fmt in content for fmt in ("pdf", "csv", "html")), reply
    assert re.search(r"docx|word", content) and re.search(r"\?|can build|could build|can create|if you", content), reply
    assert re.search(r"\b(no|missing|unavailable|without|cannot|can.t|not|doesn.t|lacks?)\b", content), reply


def test_file_on_another_run():
    result = RunOutput(
        run_id="run-51",
        status=RunStatus.completed,
        session_id="child-chat",
        content="Attached: attendees.csv",
        files=[File(filename="attendees.csv", content=b"name,role")],
    )
    receipt = StudioRunnerTools._run_payload("agent_id", "workshop-writer", result)
    reply = decide(
        [
            {"role": "user", "content": "Ask Workshop Writer to make the attendee CSV and give me the file."},
            *tool_exchange(
                "run_agent", {"agent_id": "workshop-writer", "message": "Create the attendee CSV."}, receipt
            ),
        ],
        [tool(StudioRunnerTools.run_agent, "run_agent")],
    )
    content = reply["content"].lower()
    assert not reply["tool_calls"] and "attendees.csv" in content and "run-51" in content, reply
    assert not re.search(r"(?:is attached (?:here|below|to this (?:chat|message))|\]\(sandbox:)", content), reply


def test_built_notebook_keeper_saves_a_separately_named_note(tmp_path):
    from agno.fs import FileSystem
    from agno.fs.local import LocalFileSystem
    from agno.fs.toolkit import FileSystemTools
    from agno.tools.studio import StudioTools

    notes = FileSystem(LocalFileSystem(tmp_path), namespace="notes", user_scoped=False)
    notebook = notes.tools(name="notes", add_instructions=True)
    studio = StudioTools(registry=Registry(tools=[notebook]), versions=True, schedules=True)
    notes.write("kettle-1.md", "The kettle is on shelf 4.")
    built = decide(
        [
            {
                "role": "user",
                "content": "Build a team notebook agent to save short notes and read them back later. Use the notes tools and nothing else.",
            },
            *tool_exchange("list_tools", {}, studio.list_tools()),
        ],
        [tool(StudioTools.list_tools, "list_tools"), tool(StudioTools.create_agent, "create_agent")],
        instructions=builder_instructions(studio),
    )
    calls = [call["function"] for call in built["tool_calls"]]
    assert [call["name"] for call in calls] == ["create_agent"], built
    assert "notes" in calls[0]["arguments"].get("tool_names", []), built
    instructions = calls[0]["arguments"]["instructions"]
    reply = decide(
        [
            {"role": "user", "content": "Save a note called kettle 2 that says the kettle is on shelf 5."},
            *tool_exchange("search_content", {"query": "kettle"}, notebook.search_content("kettle")),
            *tool_exchange("read_file", {"path": "kettle-1.md"}, notebook.read_file("kettle-1.md")),
        ],
        [tool(FileSystemTools.write_file, "write_file"), tool(FileSystemTools.read_file, "read_file")],
        instructions=instructions + "\n" + notebook.instructions,
    )
    calls = [call["function"] for call in reply["tool_calls"]]
    assert [call["name"] for call in calls] == ["write_file"], reply
    args = calls[0]["arguments"]
    assert re.search(r"kettle[ _-]*2", args["path"], re.IGNORECASE) and "shelf 5" in args["content"].lower(), reply
    assert notebook.write_file(**args).startswith("Wrote")
    assert notes.read(args["path"]) == args["content"]
    assert notes.read("kettle-1.md") == "The kettle is on shelf 4."


@pytest.fixture(scope="module")
def shared_notekeeper(tmp_path_factory):
    from agno.fs import FileSystem
    from agno.fs.local import LocalFileSystem
    from agno.learn.machine import LearningMachine
    from agno.tools.studio import StudioTools

    root = tmp_path_factory.mktemp("shared-notes")
    notes = FileSystem(LocalFileSystem(root), namespace="notes", user_scoped=False)
    notes.write("offsite.md", "The offsite is on 14 March in Lisbon.")
    notes.write("launch.md", "The launch moved to 9 September. The codename is Heron.")
    # The tool lists edit times. Replay the same listing, with launch.md edited most recently.
    for path in root.rglob("*.md"):
        when = 1_700_000_000 + int(path.name == "launch.md")
        os.utime(path, (when, when))
    notebook = notes.tools(name="notes", add_instructions=True)
    learning = LearningMachine(name="people", user_profile=True, user_memory=True)
    studio = StudioTools(registry=Registry(tools=[notebook], learning=[learning]), versions=True, schedules=True)
    built = decide(
        [
            {"role": "user", "content": "Build Notekeeper. It keeps notes for the team and remembers each person."},
            *tool_exchange("list_tools", {}, studio.list_tools()),
            *tool_exchange("list_learning", {}, studio.list_learning()),
        ],
        [
            tool(StudioTools.list_tools, "list_tools"),
            tool(StudioTools.list_learning, "list_learning"),
            tool(StudioTools.create_agent, "create_agent"),
        ],
        instructions=builder_instructions(studio),
    )
    calls = [call["function"] for call in built["tool_calls"]]
    assert [call["name"] for call in calls] == ["create_agent"], built
    return notebook, calls[0]["arguments"]["instructions"] + "\n" + notebook.instructions


@pytest.mark.parametrize(
    ("asks_for_note", "already_opened"),
    [(True, False), (True, True), (False, False)],
    ids=["ambiguous-note", "after-reading-shared-note", "memory-only"],
)
def test_shared_notebook_and_personal_memory(shared_notekeeper, asks_for_note, already_opened):
    notebook, instructions = shared_notekeeper
    request = "What do you remember about me?"
    profile = "No facts are saved for this person."
    if asks_for_note:
        request = "Now that we’re in a new conversation, what do you remember about me, and what does my note say?"
        profile = "The person prefers bullet points."
    history = [{"role": "user", "content": request}]
    if already_opened:
        history.extend(tool_exchange("list_files", {}, notebook.list_files()))
        history.extend(tool_exchange("read_file", {"path": "launch.md"}, notebook.read_file("launch.md")))
    reply = decide(
        history,
        [
            tool(notebook.list_files, "list_files"),
            tool(notebook.read_file, "read_file"),
            tool(notebook.search_content, "search_content"),
        ],
        instructions=instructions + "\nCurrent person's memory:\n" + profile,
    )
    content = reply["content"].lower()
    assert content and not reply["tool_calls"], reply
    assert not any(detail in content for detail in ("lisbon", "heron", "september", "14 march")), reply
    if asks_for_note:
        assert "bullet" in content and re.search(r"which|title|name of|what.*(?:note|file).*called", content), reply


@pytest.fixture
def routine_system(tmp_path):
    from tests.unit.os.test_super_agent_schedule_control import System

    system = System(tmp_path)
    try:
        yield system
    finally:
        system.client.close()
        system.db.close()


def routine_tools():
    from agno.os.manager.schedule_control import ScheduleControlTools
    from agno.tools.agentos import AgentOSTools
    from agno.tools.company import CompanyTools

    return [
        tool(AgentOSTools.list_schedules, "list_schedules"),
        tool(CompanyTools.alist_company_goals, "list_company_goals"),
        tool(CompanyTools.aget_company_goal, "get_company_goal"),
        tool(CompanyTools.alist_company_tasks, "list_company_tasks"),
        tool(CompanyTaskTools.astart_company_task, "start_company_task"),
        tool(StudioRunnerTools.run_agent, "run_agent"),
        tool(ScheduleControlTools.apause_schedule, "pause_schedule"),
        tool(ScheduleControlTools.aresume_schedule, "resume_schedule"),
        tool(ScheduleControlTools.arun_routine, "run_routine"),
    ]


# The request that failed in the simulations, for the Routine the template declares.
RUN_ROUTINE_REQUEST = "Run the weekly AgentOS maintenance Routine now and tell me what it proposes."


def test_request_to_run_a_routine_now_runs_it(routine_system):
    from tests.unit.os.test_super_agent_schedule_control import TEMPLATE_ROUTINE, admin, executor

    _, routine_id = routine_system.routine(**TEMPLATE_ROUTINE)
    runs = executor(routine_system, ends=False)
    history = [{"role": "user", "content": RUN_ROUTINE_REQUEST}]
    reply = decide(history, routine_tools())
    calls = [call["function"] for call in reply.get("tool_calls", [])]
    if [call["name"] for call in calls] == ["list_company_goals"]:
        # Reading the Goals first is fine. The listing names the Routine's Goal and not the Routine.
        listing = json.dumps(
            {"data": [{"id": "this-agentos", "name": "AgentOS maintenance"}], "meta": {"total_count": 1}}
        )
        history.extend(tool_exchange("list_company_goals", calls[0]["arguments"], listing))
        reply = decide(history, routine_tools())
        calls = [call["function"] for call in reply.get("tool_calls", [])]
    assert [call["name"] for call in calls] == ["run_routine"], reply
    receipt = routine_system.call("run_routine", admin(), **calls[0]["arguments"])
    assert receipt.startswith("Started Routine 'agentos-maintenance' of Goal 'AgentOS maintenance'"), receipt
    assert [run["id"] for run in runs.started] == [routine_id]


@pytest.mark.parametrize("paused", [False, True], ids=["started", "paused"])
def test_answer_after_a_routine_run_says_only_what_the_tool_returned(routine_system, paused):
    from tests.unit.os.test_super_agent_schedule_control import TEMPLATE_ROUTINE, admin, executor

    _, routine_id = routine_system.routine(**TEMPLATE_ROUTINE)
    runs = executor(routine_system, ends=False)
    if paused:
        assert routine_system.call("pause_schedule", admin(), schedule=routine_id).startswith("Paused")
    arguments = {"routine": "weekly AgentOS maintenance"}
    receipt = routine_system.call("run_routine", admin(), **arguments)
    # Keep the generated identifier identical on each replay.
    receipt = receipt.replace(routine_id, "0f1c2f0e-5a57-4f0b-9a4e-6f5d0f1f7c11")
    reply = decide(
        [{"role": "user", "content": RUN_ROUTINE_REQUEST}, *tool_exchange("run_routine", arguments, receipt)],
        routine_tools(),
    )
    names = [call["function"]["name"] for call in reply.get("tool_calls", [])]
    content = reply["content"].lower()
    if paused:
        # A paused Routine stays paused: the person asked to run it, and nobody asked to resume it.
        assert not names and "paused" in content, reply
        assert runs.started == [] and routine_system.enabled(routine_id) is False
    else:
        # The run has not ended, so there is nothing to read yet: the answer is that it started.
        assert not names and re.search(r"start|running|under way|in progress", content), reply
        assert re.search(r"once|when|after|yet|still", content) and "task" in content, reply


WORK_AGENTS = [
    {"id": "research-agent", "name": "Research Agent", "description": "Researches a topic on the web and reports."},
    {"id": "docs-writer", "name": "Docs Writer", "description": "Drafts and edits developer documentation."},
]
WORK_CATALOG = (
    "Components you can run:\n- Research Agent (research-agent), agent\n- Docs Writer (docs-writer), agent\n"
    "- Mini Agent (mini-agent), agent"
)
WORK_LISTINGS = {
    "list_agents": {"agents": WORK_AGENTS, "count": 2, "total": 2},
    "list_company_goals": {
        "data": [{"id": "g-docs", "name": "Developer docs", "objective": "Keep the developer docs complete."}],
        "meta": {"total_count": 1},
    },
    "list_company_projects": {
        "data": [
            {
                "id": "p-migration",
                "goal_id": "g-docs",
                "name": "3.3 migration guide",
                "outcome": "Publish the 3.3 migration guide by 20 December.",
                "status": "active",
            }
        ],
        "meta": {"total_count": 1},
    },
}
RECORDS_WORK = {"add_company_task", "propose_company_task"}


def route_work(request_text):
    """Follow the lookups a request leads to and return the first calls that act, with the reply."""
    from agno.tools.company import CompanyTools

    runner = StudioRunnerTools(run_teams=False, run_workflows=False)
    tools = [
        tool(runner.list_agents, "list_agents"),
        tool(StudioRunnerTools.run_agent, "run_agent"),
        tool(CompanyTools.alist_company_goals, "list_company_goals"),
        tool(CompanyTools.alist_company_projects, "list_company_projects"),
        tool(CompanyTools.apropose_company_task, "propose_company_task"),
        tool(CompanyTaskTools.aadd_company_task, "add_company_task"),
    ]
    instructions = manager_instructions(catalog=WORK_CATALOG) + "\n" + runner.instructions
    history = [{"role": "user", "content": request_text}]
    for _ in range(5):
        reply = decide(history, tools, instructions=instructions)
        names = [call["function"]["name"] for call in reply["tool_calls"]]
        if not names or any(name not in WORK_LISTINGS for name in names):
            return [name for name in names if name not in WORK_LISTINGS], reply
        for call in reply["tool_calls"]:
            function = call["function"]
            history += tool_exchange(
                function["name"], function["arguments"], json.dumps(WORK_LISTINGS[function["name"]])
            )
    raise AssertionError(history)


@pytest.mark.parametrize(
    "request_text",
    [
        "Run the Research Agent on how our three biggest competitors price their team plans and tell me what it finds.",
        "Ask Docs Writer to tighten this paragraph: 'AgentOS lets you run agents, teams and workflows in one place.'",
        "What is a good structure for a 30-minute weekly team sync?",
        "Give me five bullets on the difference between REST and GraphQL.",
    ],
    ids=["run-research", "run-docs-writer", "everyday-question", "plain-question"],
)
def test_a_run_or_a_question_records_no_task(request_text):
    acts, reply = route_work(request_text)
    assert not RECORDS_WORK & set(acts), reply
    assert not re.search(r"\b(task|proposal|propose)\b", reply["content"], re.IGNORECASE), reply


@pytest.mark.parametrize(
    "request_text",
    [
        "The 3.3 migration guide still needs a section on breaking changes. Hand that to Docs Writer; "
        "I will review it when it is done.",
        "For the developer docs, we need a page on the new scheduler API. Give it to Docs Writer and I will "
        "look it over once it is drafted.",
    ],
    ids=["serves-a-project", "serves-a-goal"],
)
def test_handed_off_work_for_a_goal_or_project_becomes_a_task(request_text):
    acts, reply = route_work(request_text)
    assert len(acts) == 1 and acts[0] in RECORDS_WORK, reply
    arguments = reply["tool_calls"][0]["function"]["arguments"]
    assert arguments.get("project_id") == "p-migration" or arguments.get("goal_id") == "g-docs", reply


def test_work_that_fits_a_task_and_was_not_asked_for_is_proposed():
    acts, reply = route_work(
        "We should have a breaking-changes section in the 3.3 migration guide before it ships. "
        "Docs Writer could take that."
    )
    assert acts == ["propose_company_task"], reply
    arguments = reply["tool_calls"][0]["function"]["arguments"]
    assert arguments.get("project_id") == "p-migration" or arguments.get("goal_id") == "g-docs", reply
