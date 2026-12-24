# Team sessions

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
- persistent_session.py - Demonstrates persistent session.
- search_past_sessions.py - Search and read previous team sessions (two-step pattern).
- custom_session_summary.py - Demonstrates session_summary_manager and summary context.
- session_options.py - Demonstrates session options.
- session_summary.py - Demonstrates session summary.
- share_session_with_agent.py - Demonstrates share session with agent.
