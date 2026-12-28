# Team tools

## Run a tool example

From the repository root, install `agno` and `openai` and set `OPENAI_API_KEY`. Model calls can incur charges. These examples use fictional records.

### [Choose members for each request](callable_members.py)

```bash
python cookbook/03_teams/02_tools/callable_members.py
```

The first request goes to a team with just a writer. The second also needs a researcher. Look for the printed list of available members before each answer. Change `needs_research` to `False` on the second request to keep the writer alone.

With `cache_callables=False`, Agno evaluates `pick_members` for each run. Compare the same pattern for [choosing an agent’s tools](../../02_agents/03_tools/session_state_tools.py).

### [Use an async member tool](async_tools.py)

Delegate two support ticket lookups to an analyst and stream the team’s answer. Look for a drop from 48 to 36 tickets, or 25 percent. Change this week’s count and compare the result.

```bash
python cookbook/03_teams/02_tools/async_tools.py
```

### [Time team and member tools](tool_hooks.py)

Track both the stock check and the delegation that calls it. Compare the stock and delegation timers. Change the order from six desks to three and check availability again.

```bash
python cookbook/03_teams/02_tools/tool_hooks.py
```

## Inspect the tools a leader can see

Run this example from the repository root in an activated environment. It prints two member rosters without a model key or network request.

```bash
uv pip install -e libs/agno
python cookbook/03_teams/02_tools/async_toolkit_context.py
```

The second roster lists `search_notes` and `summarize_notes` because both functions are async. Change `add_member_tools_to_context` to `False` and compare the two rosters again.

## Inspect team tools

These examples use OpenAI and local sample data. Each leader can make several requests. With the same environment and key, run the examples from the repository root.

```bash
python cookbook/03_teams/02_tools/member_information.py
python cookbook/03_teams/02_tools/member_tool_hooks.py
python cookbook/03_teams/02_tools/message_history_in_tool_hooks.py
python cookbook/03_teams/02_tools/tool_call_limit.py
python cookbook/03_teams/02_tools/tool_choice.py
```

- [Inspect the member roster](member_information.py). Look for `get_member_information` in the printed tools and compare the proposed roles.
- [Gate delegation and data access](member_tool_hooks.py). The editor can switch to daily updates. The viewer should see a denial and keep the monthly schedule. Both accounts are fictional. Changes last for the current process.
- [Count messages in hooks](message_history_in_tool_hooks.py). Look for two message counts before the member returns a simulated weather report.
- [Limit the leader to one call](tool_call_limit.py). Check which lookup ran. The other detail should remain unknown.
- [Require one named tool](tool_choice.py). The script returns the time zone directly. Change the city to Tokyo and compare the result.

## Try the FAQ first

[Use a custom FAQ](custom_tools.py). The first question has a local answer. The second should trigger the web researcher. Compare the printed calls. Use public queries only. OpenAI receives the question and tool results. The researcher can send queries to external search services.

```bash
uv pip install ddgs
python cookbook/03_teams/02_tools/custom_tools.py
python cookbook/03_teams/02_tools/custom_tools.py Japan
```
