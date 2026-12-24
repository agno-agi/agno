"""Save kernel variables in SQLite, restart the kernel and inspect the restore notice."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.tools.code import CodeMode

SESSION_ID = "code-mode-persistence"

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/code_mode.db")
    # Loading a snapshot can execute code. Only use a private, trusted store.
    snapshots = FileSystem(
        backend=db,
        namespace="code-mode",
        max_file_bytes=2_000_000,
        max_namespace_bytes=64_000_000,
    )
    code = CodeMode(fs=snapshots)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[code],
        instructions="""\
Use a Python cell on every turn.
Keep working state in named variables and inspect existing variables before using them.
""",
    )

    try:
        agent.print_response(
            "Set readings to [3, 1, 4, 1, 5, 9, 2, 6] and notes to the string 'first pass'. "
            "Confirm which variables you stored.",
            session_id=SESSION_ID,
            stream=True,
        )

        code.close()  # Flush the snapshot before discarding the live kernel.
        code.shutdown(SESSION_ID)

        output = agent.run(
            "Read the restored variables without redefining them. "
            "Report the sum of readings and the text of notes.",
            session_id=SESSION_ID,
        )
        print(output.content)

        # The first cell result includes the restore notice sent to the model.
        for message in output.messages or []:
            if message.role == "tool" and "<code_mode_restored>" in str(
                message.content
            ):
                print(
                    str(message.content).split("</code_mode_restored>")[0]
                    + "</code_mode_restored>"
                )
                break
    finally:
        code.shutdown()
