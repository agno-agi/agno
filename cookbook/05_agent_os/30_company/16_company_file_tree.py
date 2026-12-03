"""Keep what the company knows in one file tree, without a model call.

Super Agent and Mini Agent share one tree:

    wiki/                   agreed direction; a person confirms each change
    goals/<goal-id>/        status.md and what agents found
    tasks/<task-id>/        what one Task was given and what it produced
    notes/                  Super Agent's own notes

Every folder is stored in the Company file system: one store in the Company
database, with each file at its path in the tree. notes/ is shared by everyone who
talks to Super Agent, including when user isolation is on.

No page is created with the company or with a Goal: a folder holds what was written
in it. A Goal's objective is a field of the Goal, not a file.

This script makes the tool calls Super Agent would make in a chat: it saves a company
page and changes it, changes a Goal's objective, writes a Goal page, a note and a Task
file, reads the Task file and the note back through the API, and then prints what a
Task's input holds: the brief and the evidence for every executor, and a page only once
it is attached to the Task. In a chat, save_company_page and update_goal_objective pause
until the person confirms the change; here the script is that person.

Prerequisites: Install agno, sqlalchemy, openai and fastapi.
Run: .venvs/demo/bin/python cookbook/05_agent_os/30_company/16_company_file_tree.py
Try: Change a page between the read and the save; the save must be refused.
"""

import asyncio
import json
from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.company.execution import _task_input
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.registry._reserved import MINI_AGENT_ID
from agno.run import RunContext
from fastapi.testclient import TestClient

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=directory + "/company.db")
        model = OpenAIResponses(id="gpt-5.6-luna")
        agent_os = AgentOS(
            db=db,
            manager=OSManager(model=model, access_docs=False),
            company=CompanyConfig(model=model, name="Acme"),
            telemetry=False,
        )
        super_agent = agent_os.manager
        assert super_agent is not None
        files = next(tool for tool in super_agent.tools if getattr(tool, "name", None) == "company_files")
        company = next(tool for tool in super_agent.tools if getattr(tool, "name", None) == "company")
        # Agreed direction and a Goal's objective are the person's to confirm; every
        # other write does not pause.
        assert files.functions["save_company_page"].requires_confirmation
        assert company.functions["update_goal_objective"].requires_confirmation
        assert not files.functions["write_company_file"].requires_confirmation

        manager = CompanyManager(db)
        goal = manager.create(name="Documentation", objective="Help developers")
        project = manager.create_project(goal_id=goal["id"], name="Release")
        task = manager.create_task(
            goal_id=goal["id"],
            project_id=project["id"],
            title="Draft release notes",
            brief="Summarize the reviewed changes.",
        )
        goal_folder = "goals/" + goal["id"]
        task_folder = "tasks/" + task["id"]
        # Trusted application code supplies the context; identity is never a model argument.
        context = RunContext(run_id="demo", session_id="planning", user_id="alice")

        def call(tool: str, **arguments):
            function = getattr(files, tool)
            return json.loads(function(**arguments, _agno_run_context=context))

        # Chat step: "Our priority this quarter is the 3.2 release. Save that."
        # A new page is created at version 0, when there is something to put in it.
        call(
            "save_company_page",
            path="wiki/priorities.md",
            expected_version=0,
            new_text="# Priorities\n\n1. Ship the 3.2 release.",
        )
        # Chat step: "Add that the docs come second."
        # A change names the version the person saw, and is added at the end of the page.
        priorities = call("read_company_file", path="wiki/priorities.md")
        call(
            "save_company_page",
            path="wiki/priorities.md",
            expected_version=priorities["version"],
            new_text="2. Keep the changelog current.",
        )
        # A page that changed since the version the person saw is refused.
        try:
            call(
                "save_company_page",
                path="wiki/priorities.md",
                expected_version=priorities["version"],
                new_text="A change against the old version.",
            )
        except ValueError as exc:
            assert "changed since the person saw it" in str(exc)
            print("Stale save refused")
        else:
            raise AssertionError("A stale save replaced the page")
        # Chat step: "The docs are for Python developers. Make that the Goal's objective."
        # The objective is on the Goal's record, and no file is written for it. The call names the
        # objective that was read, so the person confirms a change from one text to another, and an
        # objective that changed in the meantime is not overwritten.
        read = manager.get(goal["id"])["objective"]
        changed = json.loads(
            company.update_goal_objective(
                goal_id=goal["id"],
                current_objective=read,
                new_objective="Help Python developers ship with the SDK.",
                _agno_run_context=context,
            )
        )
        try:
            company.update_goal_objective(
                goal_id=goal["id"],
                current_objective=read,
                new_objective="A change against the objective read earlier.",
                _agno_run_context=context,
            )
        except ValueError as exc:
            assert "changed after it was read" in str(exc)
            print("Stale objective change refused")
        else:
            raise AssertionError("A stale change replaced the objective")
        assert changed["objective"] == manager.get(goal["id"])["objective"]
        assert call("list_company_files", folder=goal_folder)["files"] == []
        print("Goal objective:", changed["objective"])
        # Agreed direction never changes through the plain write tool.
        try:
            call(
                "write_company_file",
                path="wiki/priorities.md",
                content="Replaced without the person",
                expected_version=2,
            )
        except PermissionError:
            print("Unconfirmed wiki write refused")
        else:
            raise AssertionError("The wiki changed without a confirmation")

        # What agents found about a Goal goes under the Goal. It is read on request.
        call(
            "write_company_file",
            path=goal_folder + "/research.md",
            content="# Research\n\nThe install page has the most exits.\n",
            expected_version=0,
        )
        # What a Task is given, and what it produces, goes in the Task's folder.
        call(
            "write_company_file",
            path=task_folder + "/changes.md",
            content="- Sessions load faster\n- New file tree\n",
        )
        # Super Agent's own notes need no confirmation and no Company permission.
        call(
            "write_company_file",
            path="notes/follow-ups.md",
            content="Ask about the docs search next week.\n",
        )

        print("Top folders:", call("list_company_files")["folders"])
        print("Goals:", call("list_company_files", folder="goals")["folders"])
        for folder in ("wiki", goal_folder, task_folder, "notes"):
            listed = call("list_company_files", folder=folder)["files"]
            print(folder + ":", [row["path"].split("/")[-1] for row in listed])
        found = call("search_company_files", query="install page")["matches"]
        assert [match["path"] for match in found] == [goal_folder + "/research.md"]

        # A person reads a Task's files and the notes through the API, as the Company
        # pages do. With authorization on, a Task's files ask for tasks:read and
        # wiki:read, and the notes for wiki:read. Each path is inside its folder.
        client = TestClient(agent_os.get_app())
        task_files = client.get("/company/tasks/" + task["id"] + "/files").json()
        print("Task files over the API:", [row["path"] for row in task_files["data"]])
        page = client.get("/company/tasks/" + task["id"] + "/files/changes.md").json()
        assert page["content"].startswith("- Sessions load faster")
        notes = client.get("/company/notes").json()
        print("Notes over the API:", [row["path"] for row in notes["data"]])
        note = client.get("/company/notes/follow-ups.md").json()
        assert note["content"] == "Ask about the docs search next week.\n"

        # The File System page shows the same tree as one file system: namespace
        # company, with the four folders under it. With authorization on,
        # filesystem:read and wiki:read read it, and tasks/ needs tasks:read too.
        listed = client.get("/filesystem/namespaces").json()["namespaces"]
        company = next(entry for entry in listed if entry["company"])
        print("On the File System page:", company["namespace"], "with id", company["id"])
        top = client.get("/filesystem/entries", params={"filesystem_id": company["id"]}).json()
        print("Under it:", [entry["path"] + "/" for entry in top["entries"]])
        assert [entry["path"] for entry in top["entries"]] == [
            "goals",
            "notes",
            "tasks",
            "wiki",
        ]
        shown = client.get(
            "/filesystem/content",
            params={
                "filesystem_id": company["id"],
                "path": task_folder + "/changes.md",
            },
        ).json()
        assert shown["content"] == page["content"]

        # The queue builds a Task's input when the Task starts. Every executor, Mini Agent
        # included, receives the brief and the evidence, and no page.
        stored = db.get_task(task["id"])
        for executor_id in ("release-writer", MINI_AGENT_ID):
            run = {**stored, "executor_type": "agent", "executor_id": executor_id}
            payload = json.loads(asyncio.run(_task_input(manager, run)))
            print(executor_id + "'s input holds:", sorted(payload))
            assert set(payload) == {"brief", "evidence"}
            assert "Python developers" not in json.dumps(payload)

        # A page reaches a run only when it is attached to the Task. It is read when the run starts.
        attached = manager.change_task_context(
            task["id"],
            add=[{"kind": "wiki", "ref": "wiki/priorities.md"}],
            user_id="alice",
        )
        payload = json.loads(asyncio.run(_task_input(manager, attached)))
        items = payload["context"]["items"]
        print("With the page attached:", [(item["ref"], item["sent"]) for item in items])
        assert [item["ref"] for item in items] == ["wiki/priorities.md"]
        text = json.dumps(payload)
        assert "3.2 release" in text and "changelog current" in text
        assert "Python developers" not in text
        assert "most exits" not in text and "Sessions load faster" not in text
        assert "docs search" not in text

        call("delete_company_file", path="notes/follow-ups.md")
        assert call("list_company_files", folder="notes")["files"] == []
        db.close()
        print("Company file tree example passed")
        print("No model call was made")
