"""Keep what the company knows in one file tree, without a model call.

Super Agent and Mini Agent share one tree:

    wiki/                   what the company has agreed; a person confirms each change
    goals/<goal-id>/        status.md and what agents found
    tasks/<task-id>/        what one Task was given and what it produced

Every folder is stored in the Company file system: one store in the Company
database, with each file at its path in the tree. Nothing in it is isolated by user.

A new company starts with one page, wiki/rules.md, with nothing in it. It holds the
company's rules, and its text is part of Super Agent's instructions on every run, so
Super Agent follows the rules without reading a page. Every other wiki page is reference.
No page is created with a Goal: a folder holds what was written in it. A Goal's
objective is a field of the Goal, not a file.

Super Agent's notes are not in this tree. They are a FileSystem given as
OSManager(notes=...): see 29_manager/manager_with_resources.py.

This script makes the tool calls Super Agent would make in a chat: it saves the first
rule and adds a second, prints the rules as Super Agent's instructions hold them, changes a
Goal's objective, writes a Goal page and a Task file, reads the Task file back through
the API, and then prints what a Task's input holds: the brief and the evidence for every
executor, and a page only once it is attached to the Task. In a chat, save_company_page
and update_goal_objective pause until the person confirms the change; here the script
is that person.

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
from agno.os.manager.company_rules import CompanyRules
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
        # Starting AgentOS gives a new company its rules page, with nothing in it.
        with TestClient(agent_os.get_app()):
            pass
        super_agent = agent_os.manager
        assert super_agent is not None
        files = next(
            tool
            for tool in super_agent.tools
            if getattr(tool, "name", None) == "company_files"
        )
        company = next(
            tool
            for tool in super_agent.tools
            if getattr(tool, "name", None) == "company"
        )
        # The wiki and a Goal's objective are the person's to confirm; every other
        # write does not pause.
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

        # An empty rules page means the company has no rules: the instructions say nothing of rules.
        rules = call("read_company_file", path="wiki/rules.md")
        assert (rules["content"], rules["version"]) == ("", 1)
        assert CompanyRules(db).read(context) is None
        # Chat step: "Remember that every release needs a changelog entry."
        # The first rule is the whole page.
        call(
            "save_company_page",
            path="wiki/rules.md",
            expected_version=rules["version"],
            new_text="- Every release needs a changelog entry.",
        )
        # Chat step: "And the 3.2 release comes before other work."
        # A change names the version the person saw, and is added at the end of the page.
        rules = call("read_company_file", path="wiki/rules.md")
        call(
            "save_company_page",
            path="wiki/rules.md",
            expected_version=rules["version"],
            new_text="- The 3.2 release comes before other work.",
        )
        # The rules are part of Super Agent's instructions on every run, each line marked.
        print("In Super Agent's instructions:")
        print(CompanyRules(db).read(context))
        # A page that changed since the version the person saw is refused.
        try:
            call(
                "save_company_page",
                path="wiki/rules.md",
                expected_version=rules["version"],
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
        # The wiki never changes through the plain write tool.
        try:
            call(
                "write_company_file",
                path="wiki/rules.md",
                content="Replaced without the person",
                expected_version=3,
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

        print("Top folders:", call("list_company_files")["folders"])
        print("Goals:", call("list_company_files", folder="goals")["folders"])
        for folder in ("wiki", goal_folder, task_folder):
            listed = call("list_company_files", folder=folder)["files"]
            print(folder + ":", [row["path"].split("/")[-1] for row in listed])
        found = call("search_company_files", query="install page")["matches"]
        assert [match["path"] for match in found] == [goal_folder + "/research.md"]

        # A person reads a Task's files through the API, as the Company pages do. With
        # authorization on, they ask for tasks:read and wiki:read. Each path is inside
        # the Task's folder.
        client = TestClient(agent_os.get_app())
        task_files = client.get("/company/tasks/" + task["id"] + "/files").json()
        print("Task files over the API:", [row["path"] for row in task_files["data"]])
        page = client.get("/company/tasks/" + task["id"] + "/files/changes.md").json()
        assert page["content"].startswith("- Sessions load faster")

        # The File System page shows the same tree as one file system: namespace
        # company, with the three folders under it. With authorization on,
        # filesystem:read and wiki:read read it, and tasks/ needs tasks:read too.
        listed = client.get("/filesystem/namespaces").json()["namespaces"]
        company = next(entry for entry in listed if entry["company"])
        print(
            "On the File System page:", company["namespace"], "with id", company["id"]
        )
        top = client.get(
            "/filesystem/entries", params={"filesystem_id": company["id"]}
        ).json()
        print("Under it:", [entry["path"] + "/" for entry in top["entries"]])
        assert [entry["path"] for entry in top["entries"]] == ["goals", "tasks", "wiki"]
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
            add=[{"kind": "wiki", "ref": "wiki/rules.md"}],
            user_id="alice",
        )
        payload = json.loads(asyncio.run(_task_input(manager, attached)))
        items = payload["context"]["items"]
        print(
            "With the page attached:", [(item["ref"], item["sent"]) for item in items]
        )
        assert [item["ref"] for item in items] == ["wiki/rules.md"]
        text = json.dumps(payload)
        assert "3.2 release" in text and "changelog entry" in text
        assert "Python developers" not in text
        assert "most exits" not in text and "Sessions load faster" not in text
        db.close()
        print("Company file tree example passed")
        print("No model call was made")
