# Team tools

## Inspect the tools a leader can see

Run this example from the repository root in an activated environment. It prints two member rosters without a model key or network request.

```bash
uv pip install -e libs/agno
python cookbook/03_teams/03_tools/async_toolkit_context.py
```

The second roster lists `search_notes` and `summarize_notes` because both functions are async. Change `add_member_tools_to_context` to `False` and compare the two rosters again.

## Run a team with tools

The other examples can make paid model calls. Set `OPENAI_API_KEY` and review the tool imports and service requirements in the example before running it.

- [Async tools](async_tools.py) combines research and page extraction.
- [Custom tools](custom_tools.py) checks an FAQ before using web search.
- [Member information](member_information.py) lets a leader look up its members.
- [Member tool hooks](member_tool_hooks.py) controls delegation by permission.
- [Message history in hooks](message_history_in_tool_hooks.py) reads the current run's messages.
- [Tool call limit](tool_call_limit.py) caps how often the team can use tools.
- [Tool choice](tool_choice.py) asks for a specific tool.
- [Tool hooks](tool_hooks.py) runs hooks around tool calls.
