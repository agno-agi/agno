# Agent tools

Run from the repository root with `agno`, `openai` and `OPENAI_API_KEY` in an activated environment. These examples use fictional data. Model calls can incur charges.

## Choose tools for a workshop

[Callable Tools Factory](01_callable_tools.py) · Compare the tool names for the attendee and the organizer. Only the organizer gets the setup notes. Try two attendees. Agno caches the selection by user or session by default. Use trusted roles and enforce access inside any real service.

```bash
python cookbook/02_agents/04_tools/01_callable_tools.py
```

[Session State Tools](02_session_state_tools.py) · With `cache_callables=False`, the same user and session can switch from greeting to farewell. Try two arrivals to see the same tool selected twice.

```bash
python cookbook/02_agents/04_tools/02_session_state_tools.py
```

[Literal Tool Parameters](04_tools_with_literal_type_param.py) · The agent previews paper size, orientation and binding without using a printer. Try A3 or stapled binding. `Literal` describes the allowed values in the tool schema.

```bash
python cookbook/02_agents/04_tools/04_tools_with_literal_type_param.py
```

## Related examples

- [Choose team members](03_team_callable_members.py) based on the needs of each run.
- [Limit an agent to one lookup](tool_call_limit.py) and check which answer is missing. Change `tool_call_limit` to 2 to allow both lookups.
- [Tool choice](tool_choice.py) asks the same forecast question three times. Install `agno` and `openai`, set `OPENAI_API_KEY` and run `python cookbook/02_agents/04_tools/tool_choice.py`. Compare the printed calls for `none`, `auto` and the named function. The forecast is local and the three model requests can incur charges.
