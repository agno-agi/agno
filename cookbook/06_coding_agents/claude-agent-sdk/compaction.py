"""Compact a Claude session and resume it in a second working directory.

Look for a manual PreCompact hook, a stored summary and the release codename
in the final answer. These turns send a sample test log to Claude.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.agents.claude.session_store import AgnoSessionStore
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus
from claude_agent_sdk import ClaudeAgentOptions, HookMatcher

SESSION_ID = "release-review"
PROJECT_KEY = "release-checks"


async def report_trigger(input_data, tool_use_id, context):
    """Claude reports manual and automatic compactions through the same hook."""
    print("Compaction trigger:", input_data.get("trigger"))
    return {}


def make_agent(workspace: Path, db: SqliteDb) -> ClaudeAgent:
    workspace.mkdir()
    return ClaudeAgent(
        id="release-reviewer",
        project_key=PROJECT_KEY,
        model="claude-sonnet-5-5",
        db=db,
        cwd=workspace,
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
        require_native_resume=True,
        options=ClaudeAgentOptions(
            hooks={"PreCompact": [HookMatcher(hooks=[report_trigger])]}
        ),
    )


def ask(agent: ClaudeAgent, prompt: str) -> None:
    result = agent.run(prompt, session_id=SESSION_ID)
    if result.status != RunStatus.completed:
        raise SystemExit(f"Claude run {result.run_id} ended with {result.status.value}")
    if result.content:
        print(result.content)


def show_summary(agent: ClaudeAgent, db: SqliteDb) -> None:
    session = agent.get_session(SESSION_ID)
    data = (session.session_data or {}) if session else {}
    if not data.get("claude_sdk_session_id"):
        raise SystemExit("No Claude session ID was saved.")

    entries = db.get_transcript_entries(
        framework=AgnoSessionStore.framework,
        project_key=PROJECT_KEY,
        session_id=data["claude_sdk_session_id"],
    )
    for entry in entries:
        if entry.get("subtype") == "compact_boundary":
            print("Found a compaction boundary in SQLite.")
        if entry.get("isCompactSummary"):
            summary = entry.get("message", {}).get("content", "")
            print("Summary preview:", str(summary)[:160])
            return
    raise SystemExit("No compacted summary was saved. Try a longer test log.")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        root = Path(directory)
        database = str(root / "runs.db")
        db = SqliteDb(db_file=database)
        first = make_agent(root / "first", db)

        # A very short conversation may not have enough context to compact.
        ask(first, "Remember the release codename ember-kite-42. Reply with OK.")
        log = "\n".join(
            f"Check {n}: retry test for build {n} passed on Linux and macOS."
            for n in range(1, 241)
        )
        ask(first, "Summarize this test log in one sentence.\n" + log)
        ask(first, "Write a one-line release note that includes the codename.")
        ask(first, "/compact")
        show_summary(first, db)

        # Reopen the database from another directory with the same project key.
        second = make_agent(root / "second", SqliteDb(db_file=database))
        ask(second, "What was the release codename? Reply with just the codename.")
