# 04_tools

Examples for callable tool factories, tool choice, and tool call limits.

## Run a tool example

From the repository root, install `agno` and `openai` and set `OPENAI_API_KEY`. Model calls can incur charges. These examples use fictional records.

### [Limit an agent to one lookup](tool_call_limit.py)

Offer two tools and let the agent call only one. Check which lookup prints a line. If status runs first, the delivery date remains unknown. Change tool_call_limit to 2 to allow both lookups.

```bash
python cookbook/02_agents/04_tools/tool_call_limit.py
```

## Files
- `01_callable_tools.py` - Vary the toolset per user role using callable factories.
- `02_session_state_tools.py` - Use session_state directly as a parameter with caching disabled.
- `03_team_callable_members.py` - Assemble team members dynamically.
- `04_tools_with_literal_type_param.py` - Use typing.Literal for tool parameters with predefined values.
- `tool_call_limit.py` - Limit the number of tool calls in a response loop.
- `tool_choice.py` - Control which tool the agent selects.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/04_tools/<file>.py`

## Choose members from session state

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data.

```bash
uv pip install -e libs/agno openai
```

[03_team_callable_members.py](03_team_callable_members.py) · Choose a writer or a research and writing team from each run's state. The first request offers only Writer. The second offers Researcher and Writer. Change needs_research to see the member list change.

```bash
python cookbook/02_agents/04_tools/03_team_callable_members.py
```
