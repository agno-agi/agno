"""A Mini Agent Task run that needs a person asks its question, and the Task shows it until it runs again."""

import asyncio
import json
import time

import pytest

from agno.company.execution import ASK_A_PERSON_TOOL, _needs_input
from agno.company.manager import AsyncCompanyManager, CompanyManager
from agno.db.schemas.tasks import NEEDS_INPUT_BLOCKER, public_task, task_run_id, task_waiting_since
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os.routers.company.runs import _task_state
from agno.registry._reserved import MINI_AGENT_ID
from tests.unit.os.test_mini_agent_tasks import SCOPES, ScriptedModel, System, headers

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

QUESTION = "Which pricing source is approved? I recommend the 2026 rate card in the wiki."
ASK = (ASK_A_PERSON_TOOL, {"question": QUESTION, "done_so_far": "Searched the wiki and the Goal's pages."})


class LatestInput(ScriptedModel):
    """Keep the input of this attempt: the session's earlier attempts come before it in the messages."""

    def invoke(self, messages, tools=None, **kwargs):
        response = super().invoke(messages, tools=tools, **kwargs)
        self.input = [str(message.content) for message in messages if message.role == "user"][-1]
        return response


@pytest.fixture
def system(tmp_path):
    value = System(tmp_path)
    yield value
    value.db.close()


def asking_task(system):
    proposal = system.proposal(brief="Write the pricing page from the approved pricing source.")
    system.accept(proposal["id"])
    return system.execute(proposal["id"], [ASK])


def listed(system, **params):
    response = system.client.get("/company/tasks", params=params, headers=headers())
    assert response.status_code == 200, response.text
    return response.json()


# ----------------------------------------------------------------- the question


def test_the_question_ends_the_run_and_is_saved_on_the_result(system):
    task = asking_task(system)
    # The tool ended the run: the model was not asked again after it.
    assert system.mini.model.turns == 1 and ASK_A_PERSON_TOOL in system.mini.model.offered
    assert task["status"] == "in_review"
    assert task["result"]["status"] == "COMPLETED" and task["result"]["needs_input"] == QUESTION
    # The result a person reads holds the question and what was done.
    assert QUESTION in task["result"]["content"] and "Searched the wiki" in task["result"]["content"]
    assert task["transitions"][-1]["reason"].startswith("Run ended with a question for a person")


def test_a_question_whose_call_failed_is_still_saved(system):
    proposal = system.proposal(brief="Write the pricing page from the approved pricing source.")
    system.accept(proposal["id"])
    # The model left out what it did so far: the call fails, and it still ends the run.
    task = system.execute(proposal["id"], [(ASK_A_PERSON_TOOL, {"question": QUESTION})])
    assert system.mini.model.turns == 1
    assert task["status"] == "in_review" and task["result"]["needs_input"] == QUESTION
    assert public_task(task)["needs_input"]["question"] == QUESTION
    assert listed(system, needs_input=True)["meta"]["total_count"] == 1


def test_a_task_that_needs_input_starts_again_only_with_its_answer(system):
    task = asking_task(system)
    path = f"/company/tasks/{task['id']}"
    refused = system.client.post(path + "/runs", headers=headers())
    assert refused.status_code == 409 and refused.json()["detail"] == NEEDS_INPUT_BLOCKER
    # Nothing was queued and the question still waits.
    assert system.db.get_task(task["id"]) == task
    assert asyncio.run(system.queue.store.get_job(task_run_id(task["id"], 2))) is None
    # A listing offers the answer, not a plain start.
    row = next(row for row in listed(system, needs_input=True)["data"] if row["id"] == task["id"])
    options = {option["target"]: option for option in row["allowed_transitions"]}
    assert options["in_progress"]["allowed"] is False and options["in_progress"]["reason"] == NEEDS_INPUT_BLOCKER
    assert options["ready"]["allowed"] is True
    answered = system.client.post(
        path + "/transitions",
        json={"target": "ready", "reason": "The 2026 rate card.", "attempt": 1},
        headers=headers(),
    )
    assert answered.status_code == 200, answered.text
    assert system.client.post(path + "/runs", headers=headers()).status_code == 202


def test_a_run_that_asks_nothing_saves_no_question(system):
    proposal = system.proposal()
    system.accept(proposal["id"])
    task = system.execute(proposal["id"])
    assert task["status"] == "in_review" and "needs_input" not in task["result"]
    assert task["transitions"][-1]["reason"] == "Execution completed; human review required"
    assert listed(system, needs_input=True)["meta"]["total_count"] == 0


def test_a_routine_run_is_not_offered_the_question_tool(system):
    from agno.company.routines import _RoutineAuthorization
    from agno.run.authorization import authorization_scope

    system.mini.model = ScriptedModel()
    with authorization_scope(lambda: _RoutineAuthorization(None, routine_id="routine", goal_id="sdk")):
        system.mini.run("Run the Routine", user_id="alice", session_id="routine")
    assert system.mini.model.offered and ASK_A_PERSON_TOOL not in system.mini.model.offered


def test_only_a_mini_agent_run_is_read_for_a_question():
    run = {"tools": [{"tool_name": ASK_A_PERSON_TOOL, "tool_args": {"question": QUESTION}}]}
    mini = {"executor_type": "agent", "executor_id": MINI_AGENT_ID}
    assert _needs_input(mini, run, []) == QUESTION
    # A named executor that holds a tool of the same name is out of scope.
    assert _needs_input({"executor_type": "agent", "executor_id": "writer"}, run, []) is None
    # A call that failed ended the run too, so its question is kept. A call that asked nothing leaves none.
    failed = {"tools": [{**run["tools"][0], "tool_call_error": True}]}
    blank = {"tools": [{"tool_name": ASK_A_PERSON_TOOL, "tool_args": {"question": "  "}}]}
    assert _needs_input(mini, failed, []) == QUESTION and _needs_input(mini, blank, []) is None
    assert _needs_input(mini, None, []) is None
    # A long question is cut.
    long = {"tools": [{"tool_name": ASK_A_PERSON_TOOL, "tool_args": {"question": "x" * 5000}}]}
    assert len(_needs_input(mini, long, [])) == 1000


def test_a_component_that_paused_in_the_task_leaves_the_question(tmp_path):
    system = System(tmp_path, pausing="agent")
    try:
        scopes = [*SCOPES, "agents:helper:run", "agents:helper:read"]
        proposal = system.proposal()
        system.accept(proposal["id"], scopes=scopes)
        task = system.execute(
            proposal["id"], [("run_agent", {"agent_id": "helper", "message": "Publish"})], scopes=scopes
        )
        assert [(entry["id"], entry["status"]) for entry in task["result"]["invoked"]] == [("helper", "PAUSED")]
        # The run was told to ask, and asked nothing: the Task still says a person is needed.
        assert "Call ask_a_person" in task["result"]["content"]
        assert task["result"]["needs_input"].startswith("The agent helper paused for a person's confirmation")
        asking = listed(system, needs_input=True)
        assert asking["meta"]["total_count"] == 1
        # The answer starts a new attempt of the Task. It does not continue the run that paused.
        action = asking["data"][0]["needs_input"]["action"]
        assert action["name"] == "answer_and_retry"
        assert action["effect"].endswith(
            "The paused run of agent helper is not continued: the new attempt works from the answer."
        )
    finally:
        system.db.close()


# ----------------------------------------------------------------- the queue


def test_the_task_list_and_the_counts_find_the_task_that_asks(system):
    task = asking_task(system)
    other = system.proposal()
    asking = listed(system, needs_input=True)
    assert [row["id"] for row in asking["data"]] == [task["id"]] and asking["meta"]["total_count"] == 1
    assert asking["data"][0]["result"]["needs_input"] == QUESTION
    assert asking["data"][0]["waiting_since"] == task["transitions"][-1]["created_at"]
    # The item a page or a reporter shows: which Task, which attempt asked, what it asked and what to do.
    assert asking["data"][0]["needs_input"] == {
        "kind": "needs_input",
        "task_id": task["id"],
        "goal_id": task["goal_id"],
        "title": task["title"],
        "attempt": 1,
        "question": QUESTION,
        "waiting_since": task["transitions"][-1]["created_at"],
        "action": {
            "name": "answer_and_retry",
            "label": "Answer and retry",
            "effect": "The answer is given to a new attempt of the Task, with the question.",
        },
    }
    # The other side of the filter is every Task that does not ask.
    assert [row["id"] for row in listed(system, needs_input=False)["data"]] == [other["id"]]
    assert listed(system, needs_input=False)["data"][0]["needs_input"] is None
    # Its stored status is still In review, and a listing by status holds it with the item.
    assert [row["needs_input"]["attempt"] for row in listed(system, status="in_review")["data"]] == [1]

    # It is counted once: as needing input, and not with the finished work in review.
    counts = system.client.get("/company/attention", headers=headers()).json()
    assert (counts["needs_input"], counts["in_review"], counts["failed"]) == (1, 0, 0)
    assert CompanyManager(system.db).attention()["needs_input"] == 1


def test_the_goal_summary_lists_the_question_on_one_line():
    from agno.company.summary import _summary_report

    asking = {
        "id": "task",
        "title": "Write the pricing page",
        "status": "in_review",
        "result": {
            "status": "COMPLETED",
            "needs_input": "Which pricing source is approved?\n\n- the rate card\n- the wiki",
        },
        "transitions": [{"from": "ready", "target": "in_progress", "attempt": 1, "created_at": 1}],
    }
    finished = {"id": "other", "title": "Draft the notes", "status": "in_review", "result": {"status": "COMPLETED"}}
    report = _summary_report({"name": "Goal"}, {}, [asking, finished], "Two Tasks wait.", "")
    waiting = report.split("## Waiting on the owner\n\n")[1].split("\n\n")[0].splitlines()
    assert waiting == [
        "- Write the pricing page: needs input: Which pricing source is approved? - the rate card - the wiki",
        "- Draft the notes: in_review",
    ]


def test_the_task_state_says_what_was_asked_and_since_when(system):
    from agno.os.manager.linked_work import _task_words

    task = asking_task(system)
    # The conversation that started the Task is not told it is finished.
    assert _task_words(task) == "its run asked a person a question, waiting for the answer"
    state = _task_state(task)
    assert state["needs_input"]["question"] == QUESTION and state["needs_input"]["attempt"] == 1
    assert state["meaning"] == "its run asked a person a question, waiting for the answer"
    assert state["waiting_since"] == task["transitions"][-1]["created_at"]


@pytest.mark.parametrize("reopen_review", [False, True], ids=["ready", "returned-to-review"])
def test_the_question_is_gone_once_the_task_runs_again(system, reopen_review):
    task = asking_task(system)
    answer = "Use the 2026 rate card."
    sent = system.client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": answer, "attempt": 1},
        headers=headers(),
    )
    assert sent.status_code == 200, sent.text
    # The answer is kept in the history with the question and the attempt it answers.
    assert sent.json()["transitions"][-1]["answers"] == {"attempt": 1, "question": QUESTION}
    assert sent.json()["needs_input"] is None
    # Answered and not yet started, the Task is no longer in the queue as one that asks.
    assert listed(system, needs_input=True)["meta"]["total_count"] == 0

    if reopen_review:
        reopened = system.client.post(
            f"/company/tasks/{task['id']}/transitions",
            json={"target": "in_review", "reason": "Review the answer before running"},
            headers=headers(),
        )
        assert reopened.status_code == 200, reopened.text

    again = system.execute(task["id"], model=LatestInput())
    # The next attempt was given the answer and the result it answers.
    sent_input = json.loads(system.mini.model.input)
    assert sent_input["review_feedback"] == answer and QUESTION in sent_input["previous_result"]["content"]
    assert sent_input["previous_result"]["needs_input"] == QUESTION
    assert sent_input["answered_question"] == {"question": QUESTION, "answer": answer}
    assert "answered_question holds the question" in sent_input["execution_context"]["instructions"]
    assert again["status"] == "in_review" and "needs_input" not in again["result"]
    assert listed(system, needs_input=True)["meta"]["total_count"] == 0
    assert system.client.get("/company/attention", headers=headers()).json()["needs_input"] == 0
    assert "needs_input" not in _task_state(again)


@pytest.mark.parametrize("status", ["done", "backlog", "cancelled"])
def test_a_task_that_left_review_no_longer_asks(system, status):
    task = asking_task(system)
    moved = system.client.post(
        f"/company/tasks/{task['id']}/transitions", json={"target": status, "reason": "Decided"}, headers=headers()
    )
    assert moved.status_code == 200, moved.text
    assert listed(system, needs_input=True)["meta"]["total_count"] == 0
    assert "needs_input" not in _task_state(system.db.get_task(task["id"]))


# ----------------------------------------------------------------- the filter, sync and async


def _store(db_file):
    """Three Tasks in a store: one in review that asks, one in review that does not, one that asked and is Done."""
    db = SqliteDb(db_file=db_file)
    company = CompanyManager(db)
    ids = [company.create_task(title=title)["id"] for title in ("Asks", "Finished", "Closed")]
    table = db._get_table(table_type="tasks")
    asked = {"status": "COMPLETED", "needs_input": QUESTION}
    with db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == ids[0]).values(status="in_review", result=asked))
        session.execute(
            table.update().where(table.c.id == ids[1]).values(status="in_review", result={"status": "COMPLETED"})
        )
        session.execute(table.update().where(table.c.id == ids[2]).values(status="done", result=asked))
    return db, ids


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_the_filter_reads_the_same_in_both_databases(tmp_path, mode):
    db_file = str(tmp_path / "company.db")
    db, ids = _store(db_file)
    try:
        if mode == "sync":
            company = CompanyManager(db)
            asking = company.list_tasks(needs_input=True)
            rest = company.list_tasks(needs_input=False)
            every = company.list_tasks()
            counts = company.attention()
        else:

            async def read():
                company = AsyncCompanyManager(AsyncSqliteDb(db_file=db_file))
                return (
                    await company.list_tasks(needs_input=True),
                    await company.list_tasks(needs_input=False),
                    await company.list_tasks(),
                    await company.attention(),
                )

            asking, rest, every, counts = asyncio.run(read())
        assert [row["id"] for row in asking[0]] == [ids[0]] and asking[1] == 1
        assert {row["id"] for row in rest[0]} == {ids[1], ids[2]} and rest[1] == 2
        assert every[1] == 3
        assert (counts["needs_input"], counts["in_review"]) == (1, 1)
    finally:
        db.close()


# ----------------------------------------------------------------- waiting since


def test_waiting_since_is_the_last_change_of_status():
    created = int(time.time()) - 7200
    task = {"created_at": created, "transitions": []}
    # A Task with no history has waited since it was created.
    assert task_waiting_since(task) == created
    task["transitions"] = [
        {"from": "backlog", "target": "ready", "created_at": created + 60},
        {"from": "ready", "target": "in_progress", "created_at": created + 120},
        {"from": "in_progress", "target": "in_review", "created_at": created + 180},
    ]
    assert task_waiting_since(task) == created + 180
    # A Ready Task given to another executor is still Ready: its wait goes on.
    ready = {"created_at": created, "transitions": [*task["transitions"][:1]]}
    ready["transitions"].append({"from": "ready", "target": "ready", "worker_changed": {}, "created_at": created + 600})
    assert task_waiting_since(ready) == created + 60
    # A move to another Project is in the history and does not restart the wait.
    task["transitions"].append({"action": "move", "reason": "Moved to another Project", "created_at": created + 900})
    assert task_waiting_since(task) == created + 180
    assert public_task(task)["waiting_since"] == created + 180


def test_giving_a_ready_task_to_another_executor_leaves_the_wait_alone(system):
    proposal = system.proposal()
    system.accept(proposal["id"])
    table = system.db._get_table(table_type="tasks")
    history = [dict(entry) for entry in system.db.get_task(proposal["id"])["transitions"]]
    history[-1]["created_at"] -= 3 * 3600
    with system.db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == proposal["id"]).values(transitions=history))
    given = system.client.post(
        f"/company/tasks/{proposal['id']}/transitions",
        json={"target": "ready", "reason": "The writer takes it", "executor_type": "agent", "executor_id": "writer"},
        headers=headers(),
    )
    assert given.status_code == 200, given.text
    assert given.json()["status"] == "ready" and given.json()["executor_id"] == "writer"
    assert given.json()["waiting_since"] == history[-1]["created_at"]


def test_an_edit_of_the_task_leaves_the_wait_alone(system):
    task = asking_task(system)
    table = system.db._get_table(table_type="tasks")
    history = [dict(entry) for entry in system.db.get_task(task["id"])["transitions"]]
    history[-1]["created_at"] -= 3 * 3600
    with system.db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == task["id"]).values(transitions=history))
    edited = system.client.patch(
        f"/company/tasks/{task['id']}", json={"title": "Write the pricing page copy"}, headers=headers()
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "Write the pricing page copy"
    assert edited.json()["waiting_since"] == history[-1]["created_at"]
    assert edited.json()["needs_input"]["waiting_since"] == history[-1]["created_at"]


def test_a_proposal_has_waited_since_it_was_created(system):
    proposal = system.proposal()
    row = listed(system, status="backlog")["data"][0]
    assert row["transitions"] == [] and row["waiting_since"] == row["created_at"] == proposal["created_at"]


def test_a_listing_a_tool_returns_says_since_when_each_task_has_waited(system):
    from agno.tools.company import CompanyTools

    task = asking_task(system)
    rows = json.loads(CompanyTools(system.db).list_company_tasks(status="in_review"))["data"]
    assert [row["id"] for row in rows] == [task["id"]]
    assert rows[0]["waiting_since"] == task["transitions"][-1]["created_at"]
    assert rows[0]["result"]["needs_input"] == QUESTION
    assert rows[0]["needs_input"]["attempt"] == 1 and rows[0]["needs_input"]["question"] == QUESTION
