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
    # Save after each cell in this short, two-turn example.
    code = CodeMode(fs=snapshots, snapshot_debounce=0.0)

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

        code.shutdown(SESSION_ID)  # Flush the snapshot and discard the kernel.

        output = agent.run(
            "Read the restored variables without redefining them. "
            "Report the sum of readings and the text of notes.",
            session_id=SESSION_ID,
        )

        # Check this turn's tool output before trusting the answer.
        for message in output.messages or []:
            if message.role != "tool" or message.from_history:
                continue
            notice, end, _ = str(message.content).partition("</code_mode_restored>")
            if notice.startswith("<code_mode_restored>") and end:
                print(notice + end)
                break
        else:
            raise SystemExit("No restore notice. Check that both turns ran a cell.")

        print(output.content)
    finally:
        code.shutdown()
