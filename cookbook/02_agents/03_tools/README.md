# Agent tools

Run from the repository root with `agno`, `openai` and `OPENAI_API_KEY` in an activated environment. These examples use fictional data. Model calls can incur charges.

## Choose tools for a workshop

[Callable Tools Factory](callable_tools.py) · Compare the tool names for the attendee and the organizer. Only the organizer gets the setup notes. Try two attendees. Agno caches the selection by user or session by default. Use trusted roles and enforce access inside any real service.

```bash
python cookbook/02_agents/03_tools/callable_tools.py
```

[Session State Tools](session_state_tools.py) · With `cache_callables=False`, the same user and session can switch from greeting to farewell. Try two arrivals to see the same tool selected twice.

```bash
python cookbook/02_agents/03_tools/session_state_tools.py
```

[Literal Tool Parameters](tools_with_literal_type_param.py) · The agent previews paper size, orientation and binding without using a printer. Try A3 or stapled binding. `Literal` describes the allowed values in the tool schema.

```bash
python cookbook/02_agents/03_tools/tools_with_literal_type_param.py
```

## Control which calls the model can make

```bash
python cookbook/02_agents/03_tools/tool_choice.py
python cookbook/02_agents/03_tools/tool_call_limit.py
```

- [Choose a tool](tool_choice.py). Compare the same forecast request with `none`, `auto` and a named function. With `auto`, the model decides whether to check the forecast. The example prints every call.
- [Limit the number of calls](tool_call_limit.py). Check which order detail is missing after one lookup. Set `tool_call_limit` to 2 to allow both lookups.

## Try the same idea with a team

[Choose team members](../../03_teams/02_tools/callable_members.py) uses a function to select a writer or a researcher and writer for each request. Follow the [team tools guide](../../03_teams/02_tools/) to see how the roster changes.
