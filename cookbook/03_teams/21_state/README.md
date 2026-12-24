# state

Examples for team workflows in state.

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Files

- agentic_session_state.py - Demonstrates agentic session state.
- change_state_on_run.py - Demonstrates change state on run.
- nested_shared_state.py - Demonstrates nested shared state.
- overwrite_stored_session_state.py - Demonstrates overwrite stored session state.
- state_sharing.py - Demonstrates state sharing.

## Keep a shared shopping list

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Any session data here lasts only for the current process.

```bash
uv pip install -e libs/agno openai
```

[agentic_session_state.py](agentic_session_state.py) · Track shopping list changes across two requests in one team session. After picking up eggs, look for milk and bread in the saved list. Add another item to the first request and run again.

```bash
python cookbook/03_teams/21_state/agentic_session_state.py
```
