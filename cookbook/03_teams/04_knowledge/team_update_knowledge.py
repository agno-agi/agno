"""Add a new playbook entry and look it up from a separate team session."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team


def main() -> None:
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        playbook = Knowledge(
            vector_db=LanceDb(uri=directory, table_name="playbook"),
        )
        playbook.insert(
            name="Triage lead",
            text_content="The on-call engineer leads incident triage.",
        )
        coordinator = Agent(
            name="Coordinator",
            role="Turn the supplied playbook facts into a one-line handoff.",
            model="openai:gpt-6.1-terra",
        )
        team = Team(
            name="Operations Team",
            model="openai:gpt-6.1-terra",
            members=[coordinator],
            knowledge=playbook,
            update_knowledge=True,
            instructions="""\
When asked to save a fact, call add_to_knowledge.
For handoffs, search the playbook and ask the Coordinator to summarize the facts.
""",
        )
        team.print_response(
            "Save this playbook fact. Incident triage runs every weekday at 09:30 UTC.",
            session_id="editor",
            stream=True,
        )
        team.print_response(
            "Prepare a handoff. Who leads incident triage, and when does it run?",
            session_id="reader",
            stream=True,
        )


if __name__ == "__main__":
    main()
