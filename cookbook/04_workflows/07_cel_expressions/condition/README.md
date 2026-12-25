# Choose a branch with CEL

These examples run locally without credentials.

Run from the repository root in an active Python environment.

```bash
uv pip install -U agno cel-python
python cookbook/04_workflows/07_cel_expressions/condition/cel_additional_data.py
python cookbook/04_workflows/07_cel_expressions/condition/cel_basic.py
python cookbook/04_workflows/07_cel_expressions/condition/cel_previous_step.py
python cookbook/04_workflows/07_cel_expressions/condition/cel_previous_step_outputs.py
python cookbook/04_workflows/07_cel_expressions/condition/cel_session_state.py
```

- [cel_additional_data.py](./cel_additional_data.py) Compare the same ticket at two priorities using additional_data. The same checkout issue goes to the priority queue at 8 and the standard queue at 2.
- [cel_basic.py](./cel_basic.py) Route a ticket by looking for the word urgent in the input. Look for two destinations, the on-call desk for an urgent request and the help desk for a routine one.
- [cel_previous_step.py](./cel_previous_step.py) Route a support ticket using the previous step’s classification. The classifier runs before the condition. Its result sends one ticket to engineering and one to the service desk.
- [cel_previous_step_outputs.py](./cel_previous_step_outputs.py) Check a named step’s result before adding a review to a draft. The draft follows the research step. CEL still reads the earlier research result and requests a source check only for the unverified date.
- [cel_session_state.py](./cel_session_state.py) Count retries in one session and reset the counter after escalation. Runs one through three schedule retries. The fourth escalates and resets the count so the fifth starts at one again.
