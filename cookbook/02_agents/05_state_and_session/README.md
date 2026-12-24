# Agent state and sessions

## Find a past conversation

Set `OPENAI_API_KEY` and use the [demo environment](../../../scripts/demo_setup.sh). Each example makes paid model requests. Both use SQLite in memory and discard the sample notes on exit.

```bash
.venvs/demo/bin/python cookbook/02_agents/05_state_and_session/search_past_sessions.py
.venvs/demo/bin/python cookbook/02_agents/05_state_and_session/last_n_session_messages.py
```

[Search and read](search_past_sessions.py) shows how a preview differs from a full conversation. Compare Maya’s tool calls with Leo’s. Maya needs the full pasta conversation to find the second detail. Leo should see no previous notes. Try setting `num_past_session_runs_in_search` to 2 to expand each preview.

[Limit search](last_n_session_messages.py) sets the number of previous sessions to search. Look for two session previews from three travel notes. Change `num_past_sessions_to_search` to 1. Sessions saved in the same second can tie, so compare the number of previews rather than the city order.

## Files
- `agentic_session_state.py` - Agent-managed session state updates.
- `chat_history.py` - Access and manage chat history.
- `dynamic_session_state.py` - Dynamic session state with computed values.
- `last_n_session_messages.py` - Limit the number of earlier session previews.
- `persistent_session.py` - Persist sessions across restarts with a database.
- `session_options.py` - Configure session options.
- `session_state_advanced.py` - Advanced session state patterns.
- `session_state_basic.py` - Basic session state usage.
- `session_state_events.py` - Session state change events.
- `session_state_manual_update.py` - Manually update session state.
- `session_state_multiple_users.py` - Session state with multiple users.
- `search_chat_history.py` - Find something said in an earlier turn that is out of the history window.
- `search_chat_history_corrections.py` - A value corrected mid-session: the search shows both turns and the agent uses the later one.
- `search_past_sessions.py` - Search and read previous sessions (two-step pattern).
- `session_summary.py` - Enable session summaries for context compression.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require PostgreSQL: `./cookbook/scripts/run_pgvector.sh`

## Run
- `.venvs/demo/bin/python cookbook/02_agents/05_state_and_session/<file>.py`
