# Agent state and sessions

## Keep a shopping list

Use a virtual environment with `agno`, `openai` and `sqlalchemy` installed. Set `OPENAI_API_KEY` and run from the repository root. Model requests can incur charges. Use sample information. These examples keep state in memory for one script invocation.

```bash
python cookbook/02_agents/05_state_and_session/session_state_basic.py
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
python cookbook/02_agents/05_state_and_session/session_state_events.py
```

[Update Session State](session_state_manual_update.py) · The first turn adds milk and eggs. Python adds chocolate. Check the stored list before asking the agent to read it back. Change the extra grocery. The database lives in memory.

```bash
python cookbook/02_agents/05_state_and_session/session_state_manual_update.py
```

## Inspect and edit a shopping list

[Session State Events](session_state_events.py) · Compare the answer with the shopping list in the final event. Change a grocery and rerun. The in-memory SQLite database starts empty each time.

```bash
python cookbook/02_agents/05_state_and_session/session_state_events.py
```

[Update Session State](session_state_manual_update.py) · The first turn adds milk and eggs. Python adds chocolate. Check the stored list before asking the agent to read it back. Change the extra grocery. The database lives in memory.

```bash
python cookbook/02_agents/05_state_and_session/session_state_manual_update.py
```

## Find a past conversation

Set `OPENAI_API_KEY` and use the [demo environment](../../../scripts/demo_setup.sh). Each example makes paid model requests. Both use SQLite in memory and discard the sample notes on exit.

```bash
.venvs/demo/bin/python cookbook/02_agents/05_state_and_session/search_past_sessions.py
.venvs/demo/bin/python cookbook/02_agents/05_state_and_session/last_n_session_messages.py
```

[Search and read](search_past_sessions.py) shows how a preview differs from a full conversation. Compare Maya’s tool calls with Leo’s. Maya needs the full pasta conversation to find the second detail. Leo should see no previous notes. Try setting `num_past_session_runs_in_search` to 2 to expand each preview.

[Limit search](last_n_session_messages.py) sets the number of previous sessions to search. Look for two session previews from three travel notes. Change `num_past_sessions_to_search` to 1. Sessions saved in the same second can tie, so compare the number of previews rather than the city order.

## More examples
- [Session metadata](metadata_resolution.py) compares agent defaults, saved settings and a request override. With `agno`, `openai` and `OPENAI_API_KEY` configured, run `python cookbook/02_agents/05_state_and_session/metadata_resolution.py`. Look for free, premium and enterprise in that order. The three model calls can incur charges.
- `search_chat_history_corrections.py` - A value corrected mid-session: the search shows both turns and the agent uses the later one.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require PostgreSQL: `./cookbook/scripts/run_pgvector.sh`

## Run
- `.venvs/demo/bin/python cookbook/02_agents/05_state_and_session/<file>.py`

## Read and reopen a conversation

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges. The SQLite examples use memory or temporary storage. A new invocation starts fresh. Summaries require additional requests.

[chat_history.py](chat_history.py) · Look for the first question about mint in both transcripts. The second transcript adds the follow-up and the reply. The SQLite database lives in memory.

```bash
python cookbook/02_agents/05_state_and_session/chat_history.py
```

[persistent_session.py](persistent_session.py) · The first agent saves a question about three pots of mint. A fresh agent opens the same SQLite file to answer the follow-up. Look for two saved messages, then four. Both connections close before the temporary directory is removed. `store=False` makes the second request replay messages from SQLite without a provider response ID.

```bash
python cookbook/02_agents/05_state_and_session/persistent_session.py
```

[session_options.py](session_options.py) · Both runs can use the meeting day. Run again with `--keep-copies` to compare how many earlier messages are saved with the final run. The named conversation still contains the original exchange in both cases.

```bash
python cookbook/02_agents/05_state_and_session/session_options.py
```

[session_summary.py](session_summary.py) · Read the saved study summary after each answer. The tutor gets the summary on the next turn. The summary manager considers up to three recent runs. Summaries can omit details, so compare them with the original requests.

```bash
python cookbook/02_agents/05_state_and_session/session_summary.py
```
