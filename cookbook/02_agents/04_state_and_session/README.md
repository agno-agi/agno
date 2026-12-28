# Agent state and sessions

Use session state for values your application can read and change, such as a shopping list. Use history to carry an earlier question into the next turn. To recall a preference across sessions, see [memory and learning](../05_memory_and_learning/).

Run from the repository root in an activated environment. Set `OPENAI_API_KEY` and use fictional details. OpenAI receives the prompts and tool results. Responses and summaries can incur charges. Only the [research examples](#keep-research-notes-between-runs) keep local data after the program exits.

## Keep a shopping list

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/02_agents/04_state_and_session/session_state_basic.py
```

- [Save a shopping list](session_state_basic.py). Compare the agent’s words with the list read back from SQLite. Add one more grocery to the request.
- [Update groceries across turns](session_state_advanced.py). Watch the list change after each request. The final list should contain milk and bread. Try removing an item twice.
- [Separate shoppers and trips](session_state_multiple_users.py). Compare Maya’s home list with her picnic list and Leo’s home list. Add a second item to Leo’s trip. Use separate session IDs for each shopper and trip. This example assumes the application already knows the user.
- [Use the built-in state tool](agentic_session_state.py). Look for `update_session_state` and compare the lists before and after buying eggs. Try adding another grocery.
- [Save a profile with a tool hook](dynamic_session_state.py). The hook records the profile after creation. The next turn looks it up with a second tool. Try a different customer ID in the lookup.

See the [state guides](../../99_docs/state/) for changing a profile at run time and replacing saved state.

## Inspect and edit a shopping list

[Session State Events](session_state_events.py) · Compare the answer with the shopping list in the final event. Change a grocery and rerun. The in-memory SQLite database starts empty each time.

```bash
python cookbook/02_agents/04_state_and_session/session_state_events.py
```

[Update Session State](session_state_manual_update.py) · The first turn adds milk and eggs. Python adds chocolate. Check the stored list before asking the agent to read it back. Change the extra grocery. The database lives in memory.

```bash
python cookbook/02_agents/04_state_and_session/session_state_manual_update.py
```

## Read and reopen a conversation

[chat_history.py](chat_history.py) · Look for the first question about mint in both transcripts. The second transcript adds the follow-up and the reply. The SQLite database lives in memory.

```bash
python cookbook/02_agents/04_state_and_session/chat_history.py
```

[persistent_session.py](persistent_session.py) · The first agent saves a question about three pots of mint. A fresh agent opens the same SQLite file to answer the follow-up. Look for two saved messages, then four. Both connections close before the temporary directory is removed. `store=False` makes the second request replay messages from SQLite without a provider response ID.

```bash
python cookbook/02_agents/04_state_and_session/persistent_session.py
```

[session_options.py](session_options.py) · Both runs can use the meeting day. Run again with `--keep-copies` to compare how many earlier messages are saved with the final run. The named conversation still contains the original exchange in both cases.

```bash
python cookbook/02_agents/04_state_and_session/session_options.py
```

[session_summary.py](session_summary.py) · Read the saved study summary after each answer. The tutor gets the summary on the next turn. The summary manager uses the tutor’s model and considers up to three recent runs. Summaries can omit details, so compare them with the original requests.

```bash
python cookbook/02_agents/04_state_and_session/session_summary.py
```

## Search within one session

Both agents see the last two turns and can search older messages by literal text.
SQLite keeps this conversation in memory until the script exits. The model receives
each message and any search results. These examples make several paid requests.

```bash
python cookbook/02_agents/04_state_and_session/search_chat_history.py
python cookbook/02_agents/04_state_and_session/search_chat_history_corrections.py
```

- [Find a database name](search_chat_history.py). Look for the staging name from turn one in the search result. Try changing the name.
- [Find the latest budget](search_chat_history_corrections.py). Look for both values in turn order. The correction to 6,000 dollars should take precedence over 4,200.

## Find a past conversation

Install the async SQLite driver for these examples. Compare what two different users can retrieve, then change the number of earlier sessions the agent can see.

```bash
uv pip install aiosqlite
python cookbook/02_agents/04_state_and_session/search_past_sessions.py
python cookbook/02_agents/04_state_and_session/last_n_session_messages.py
```

[Search and read](search_past_sessions.py) shows how a preview differs from a full conversation. Compare Maya’s tool calls with Leo’s. Maya needs the full pasta conversation to find the second detail. Leo should see no previous notes. Try setting `num_past_session_runs_in_search` to 2 to expand each preview.

[Limit search](last_n_session_messages.py) sets the number of previous sessions to search. Look for two session previews from three travel notes. Change `num_past_sessions_to_search` to 1. Sessions saved in the same second can tie, so compare the number of previews rather than the city order.

## Override session metadata

[Session metadata](metadata_resolution.py) compares agent defaults, saved settings and a request override. Run `python cookbook/02_agents/04_state_and_session/metadata_resolution.py`. Look for free, premium and enterprise in that order.

## Keep research notes between runs

Run each script twice from the same directory. SQLite keeps the data in `tmp/research/`. The [research session](research_session.py) recalls the original question from `storage.db`. The [watchlist](watchlist.py) restores the saved symbols from `state.db` before editing them. Change the file names to try a fresh run without overwriting earlier results.

```bash
python cookbook/02_agents/04_state_and_session/research_session.py
python cookbook/02_agents/04_state_and_session/watchlist.py
```
