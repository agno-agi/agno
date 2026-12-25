"""Choose a support namespace for each user with a tool factory."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.run import RunContext

VIP_USERS = {"alice"}


if __name__ == "__main__":
    db_file = f"tmp/agent_fs_factory_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    db = SqliteDb(db_file=db_file)

    def fs_for_user(run_context: RunContext) -> list:
        # Require a trusted user ID before choosing a namespace.
        if not run_context.user_id or not run_context.user_id.strip():
            raise ValueError(
                "this agent's files require a user_id and none was provided for this run"
            )
        tier = "vip" if run_context.user_id in VIP_USERS else "standard"
        namespace = f"support/{tier}/{{user_id}}"
        return [FileSystem(db, namespace=namespace).tools()]

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=fs_for_user,
        instructions=f"""\
You are a support assistant. Keep your case notes in your files.
{FileSystem.instructions()}
""",
    )

    agent.print_response(
        "Note in cases/open.md: alice reported a login issue.",
        user_id="alice",
        session_id="alice-case",
    )
    agent.print_response(
        "Note in cases/open.md: carol asked about invoices.",
        user_id="carol",
        session_id="carol-case",
    )

    print("namespaces chosen by the factory:")
    vip = FileSystem(db, namespace="support/vip/{user_id}").resolve(user_id="alice")
    standard = FileSystem(db, namespace="support/standard/{user_id}").resolve(
        user_id="carol"
    )
    print("support/vip/alice      ->", repr(vip.read("cases/open.md")))
    print("support/standard/carol ->", repr(standard.read("cases/open.md")))
