"""
Bounded Session Read
=============================

By default every run loads all the runs of its session from the database, even
though only the last `num_history_runs` reach the model. On a session with
thousands of runs that is the dominant cost of each turn.

`bounded_session_read=True` makes the run read only the most recent runs it
needs (exactly `num_history_runs`). The prompt is the same as with a full
read, and the new run is numbered by the database, so the session keeps its
order.

It applies to SQLite, Postgres, MySQL and SingleStore. The session is still read
in full when something needs the whole of it: `cache_session`, the chat and tool
call history tools, session summaries, compaction, `num_history_messages`, tools
that take media (`images`, `videos`, `audios`, `files`) or come from a factory,
and `continue_run`.

Session metrics are carried forward from the stored total instead of being
recomputed from every run, so a total that has drifted stays off until a turn
reads the whole session.
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
db = SqliteDb(db_file="tmp/bounded_session_read.db")

agent = Agent(
    model=OpenAIResponses(id="gpt-5-mini"),
    db=db,
    add_history_to_context=True,
    num_history_runs=3,
    # Read only the runs the history needs, not every run of the session
    bounded_session_read=True,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    session_id = "long_running_session"

    for city in ["Paris", "Tokyo", "Lima", "Oslo", "Cairo"]:
        agent.run(f"Remember that I visited {city}.", session_id=session_id)

    # Only the last three turns are in the context, as with a full read
    agent.print_response("Which cities did I tell you about most recently?", session_id=session_id)

    # The session still holds every run, in order
    runs, total = db.get_runs(session_id=session_id, deserialize=False)
    print(f"Runs stored in the session: {total}")
    print(f"Run indexes: {sorted(run['run_index'] for run in runs)}")
