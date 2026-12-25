# Team state

Activate a virtual environment at the Agno repository root and set `OPENAI_API_KEY` privately. The leader and members can make several paid requests. Use only sample data. These examples keep their local state in memory for each process.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/21_state/change_state_on_run.py
python cookbook/03_teams/21_state/overwrite_stored_session_state.py
python cookbook/03_teams/21_state/state_sharing.py
python cookbook/03_teams/21_state/state_sharing.py --report
```

- [Fill instructions from state](change_state_on_run.py). Compare the two users. Each second question reloads the age from its own session.
- [Replace stored state](overwrite_stored_session_state.py). The second printout should have a pickup time and no shopping list.
- [Compare sharing across turns and within a run](state_sharing.py). The default routes two questions to an advisor. The `--report` option uses the public Hacker News API and sends results to OpenAI. Watch the writer use the researcher's earlier answer.

## Share a list across teams

```bash
python cookbook/03_teams/21_state/nested_shared_state.py
```

[Inspect a nested team](nested_shared_state.py). Shopping adds eggs and bread, Meals reads that list and Shopping removes bread. Compare the list and chore log after each turn. The root leader has to call `add_chore` to log work.

## Keep a shared shopping list

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Any session data here lasts only for the current process.

```bash
uv pip install -e libs/agno openai
```

[agentic_session_state.py](agentic_session_state.py) · Track shopping list changes across two requests in one team session. After picking up eggs, look for milk and bread in the saved list. Add another item to the first request and run again.

```bash
python cookbook/03_teams/21_state/agentic_session_state.py
```
