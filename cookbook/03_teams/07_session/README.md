# Team sessions

## Compare stored messages with history in the prompt

[Team history](persistent_session.py) runs the same conversation twice. In the first session the leader sees only the new question. In the second the leader gets up to three previous runs. Both sessions save messages in PostgreSQL. Delegating a fact lookup to the astronomer can add a tool message.

Use a disposable PostgreSQL database and set `OPENAI_API_KEY`. Requests from the leader and member can incur charges. The default database is the [local PostgreSQL container](../../scripts/run_pgvector.sh) on port 5532. To use a different database, set `TEAM_DB_URL` privately. Each execution uses fresh session IDs and leaves the conversations in the database.

```bash
uv pip install -e libs/agno openai sqlalchemy "psycopg[binary]"
python cookbook/03_teams/07_session/persistent_session.py
```

Look for a nonzero saved message count in both sessions. The second follow-up should name Neptune. Change the planet and check which reply follows the change.

## Find an earlier trip

The [session search](search_past_sessions.py) example uses the team leader to look up a travel note. It stores the sessions in memory for one run. Set `OPENAI_API_KEY` first. Model requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/03_teams/07_session/search_past_sessions.py
```

The team leader handles the lookup directly. Look for a search and a read for Maya, then an empty search for Leo. Try a second note in the hotel conversation and ask about that stay.

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Files

- chat_history.py - Demonstrates chat history.
- nested_team_history_to_members.py - Nested sub-team receives its own history via add_team_history_to_members.
- persistent_session.py - Compare history in storage and in the next prompt.
- search_past_sessions.py - Search and read previous team sessions (two-step pattern).
- share_session_with_agent.py - Demonstrates share session with agent.

## Name a team session or reuse a summary

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges. Summaries require additional requests.

[session_summary.py](session_summary.py) · The team can use the first turn’s summary when planning another activity. Read the summary after each reply and try `--async` for asynchronous runs and retrieval.

```bash
python cookbook/03_teams/07_session/session_summary.py
```

[session_options.py](session_options.py) · The team uses a session cache while it drafts two book club announcements. Compare stored messages with the text in the chat history. Pass `--generate` to request a name from the model instead of setting one manually.

```bash
python cookbook/03_teams/07_session/session_options.py
```

## Compare summaries with delegated history

Run from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Model requests can incur charges, including member calls. Use fictional data. These two examples keep sessions in memory within one process.

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/07_session/custom_session_summary.py
python cookbook/03_teams/07_session/nested_team_history_to_members.py
```

[Customize Team Session Summaries](custom_session_summary.py) · `SessionSummaryManager` uses a separate `gpt-5-mini` call to update the summary. With `add_session_summary_to_context=True`, the next request in the same session can refer to the saved plan. Compare the topics after adding rollout milestones.

[Give a Nested Team Its Own History](nested_team_history_to_members.py) · `add_team_history_to_members=True` passes a text rendering of prior runs as part of the delegated task. The sub-team sees history scoped to its ID. Look for Research after each answer to confirm that the leader chose the whole sub-team. This mechanism does not generate a summary. Try another starting number.
