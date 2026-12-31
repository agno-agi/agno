# Use session state in an agent

Run the examples behind the [agent state guide](https://docs.agno.com/state/agent/overview). Set `OPENAI_API_KEY` and use a virtual environment with `agno`, `openai` and `sqlalchemy` installed. Model calls can incur charges. The examples use sample profiles and orders. SQLite state lasts for the current process.

From the repository root, try one example at a time.

## Use state in instructions

```bash
python cookbook/99_docs/state/state_in_instructions.py
```

[state_in_instructions.py](state_in_instructions.py) · Look for Maya in the greeting. Change `user_name` and run it again. Keep `{user_name}` in the instruction string so Agno fills it at run time.

## Provide a profile on the first turn

```bash
python cookbook/99_docs/state/change_state_on_run.py
```

[change_state_on_run.py](change_state_on_run.py) · Each follow-up asks for the age without repeating the profile. Compare the two users. Try changing one age.

## Replace stored state

```bash
python cookbook/99_docs/state/overwrite_session_state.py
```

[overwrite_session_state.py](overwrite_session_state.py) · The second result should show only the pickup time. Set `overwrite_db_session_state=False` and check whether the shopping list remains.

For state changes made through tools, see [agent state and sessions](../../02_agents/04_state_and_session/).
