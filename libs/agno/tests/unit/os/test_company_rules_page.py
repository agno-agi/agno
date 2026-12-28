"""A new company starts with wiki/rules.md, with nothing in it. No other company is given the page."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from agno.company.files import CompanyFiles
from agno.company.filesystem import company_filesystem
from agno.company.manager import CompanyManager
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.fs import FileSystem
from agno.os import AgentOS, CompanyConfig


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def databases(request, tmp_path):
    """A way to start AgentOS on a database, and a synchronous database on the same file to read and write."""
    db_file = str(tmp_path / "company.db")
    reader = SqliteDb(db_file=db_file)

    def start():
        """Start AgentOS with Company on, as a deployment does, and stop it. Each start is a new process's."""
        db = (AsyncSqliteDb if request.param else SqliteDb)(db_file=db_file)
        try:
            with TestClient(AgentOS(db=db, company=CompanyConfig(name="Acme"), telemetry=False).get_app()):
                pass
        finally:
            asyncio.run(db.close()) if request.param else db.close()

    yield start, reader
    reader.close()


def stored(reader) -> dict:
    """Every file of the Company file system, with its content."""
    store = company_filesystem(reader)
    return {meta.path: store.read(meta.path) for meta in store.list()}


def test_a_new_company_holds_exactly_one_file_the_empty_rules_page(databases):
    start, reader = databases
    start()
    assert stored(reader) == {"wiki/rules.md": ""}
    page = CompanyFiles(reader).read("wiki/rules.md")
    assert (page["content"], page["version"], page["size_bytes"]) == ("", 1, 0)
    # A restart writes nothing: the page keeps its version.
    start()
    assert stored(reader) == {"wiki/rules.md": ""}
    assert CompanyFiles(reader).read("wiki/rules.md")["version"] == 1


def test_the_first_rule_saved_is_the_whole_page(databases):
    start, reader = databases
    start()
    rule = "- Every pull request needs a second reviewer."
    saved = CompanyFiles(reader).save_page("wiki/rules.md", 1, rule)
    assert saved["version"] == 2
    assert stored(reader) == {"wiki/rules.md": rule + "\n"}
    # The next rule is added after a blank line, as on any page.
    CompanyFiles(reader).save_page("wiki/rules.md", 2, "- Answer in British English.")
    assert stored(reader)["wiki/rules.md"] == rule + "\n\n- Answer in British English.\n"


def test_a_page_of_only_whitespace_takes_the_first_rule_as_the_whole_page(databases):
    _, reader = databases
    CompanyManager(reader).write_wiki(goal_id=None, path="rules.md", content=" \n\n", expected_version=0)
    asyncio.run(CompanyFiles(reader).asave_page("wiki/rules.md", 1, "- Ask Dana first."))
    assert stored(reader) == {"wiki/rules.md": "- Ask Dana first.\n"}


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("empty", ["", " \n\n"], ids=["empty", "whitespace"])
def test_a_save_made_for_a_new_page_lands_on_a_page_that_holds_nothing(tmp_path, use_async, empty):
    reader = SqliteDb(db_file=str(tmp_path / "company.db"))
    CompanyManager(reader).write_wiki(goal_id=None, path="rules.md", content=empty, expected_version=0)
    files = CompanyFiles(reader)
    # The page is at version 1. A save that names version 0, as for a new page, is not refused.
    rule = "- Every pull request needs a second reviewer."
    saved = (
        asyncio.run(files.asave_page("wiki/rules.md", 0, rule))
        if use_async
        else files.save_page("wiki/rules.md", 0, rule)
    )
    assert saved["version"] == 2
    assert stored(reader) == {"wiki/rules.md": rule + "\n"}
    # The page now holds text, so the same save is refused and the page keeps the rule.
    with pytest.raises(ValueError, match="changed since the person saw it: it is now version 2"):
        if use_async:
            asyncio.run(files.asave_page("wiki/rules.md", 0, "- Another."))
        else:
            files.save_page("wiki/rules.md", 0, "- Another.")
    assert stored(reader) == {"wiki/rules.md": rule + "\n"}
    # A page that does not exist is still created at version 0.
    assert files.save_page("wiki/pricing.md", 0, "Free for clinics.")["version"] == 1
    reader.close()


def test_the_first_rule_is_saved_through_the_tool_without_a_read_of_the_page(databases):
    from agno.run import RunContext
    from agno.tools.company_files import CompanyFileTools

    start, reader = databases
    start()
    tools = CompanyFileTools(reader)
    context = RunContext(run_id="run", session_id="chat", user_id="alice")
    # The model was given no version for the new company's empty page, and names 0.
    tools.save_company_page(
        path="wiki/rules.md", expected_version=0, new_text="- Ask Dana first.", _agno_run_context=context
    )
    assert stored(reader) == {"wiki/rules.md": "- Ask Dana first.\n"}


def test_a_deleted_rules_page_stays_deleted_across_a_restart(databases):
    start, reader = databases
    start()
    company_filesystem(reader).delete("wiki/rules.md")
    assert stored(reader) == {}
    for _ in range(2):
        start()
        assert stored(reader) == {}
    assert CompanyFiles(reader).read("wiki/rules.md") == {"path": "wiki/rules.md", "exists": False, "version": 0}


def test_a_rules_page_a_person_wrote_is_not_replaced_by_a_restart(databases):
    start, reader = databases
    start()
    CompanyFiles(reader).save_page("wiki/rules.md", 1, "- Ask Dana first.")
    start()
    assert stored(reader) == {"wiki/rules.md": "- Ask Dana first.\n"}


def test_a_company_that_has_its_details_gets_no_page_on_upgrade_or_restart(databases):
    start, reader = databases
    # A company from before this version: its details row is stored, and its wiki holds no rules page.
    reader.initialize_company("Acme", None)
    for _ in range(2):
        start()
        assert stored(reader) == {}


@pytest.mark.parametrize("holds", ["a Goal", "a wiki page"])
def test_a_company_from_before_details_were_stored_gets_no_page(databases, holds):
    start, reader = databases
    # Company stored Goals and pages before it stored details, so such a company has no details row.
    if holds == "a Goal":
        CompanyManager(reader).create(name="SDK")
    else:
        CompanyManager(reader).write_wiki(
            goal_id=None, path="pricing.md", content="Starter is $49.\n", expected_version=0
        )
    before = stored(reader)
    start()
    assert stored(reader) == before and "wiki/rules.md" not in before


def test_no_page_is_created_outside_the_company_file_system(databases):
    start, reader = databases
    start()
    for namespace in ("company/wiki", "default"):
        assert FileSystem(reader, namespace=namespace, user_scoped=False).list() == []
