# Select a route with CEL

These examples run locally without credentials.

Run from the repository root in an active Python environment.

```bash
uv pip install -U agno cel-python
python cookbook/04_workflows/07_cel_expressions/router/cel_additional_data_route.py
python cookbook/04_workflows/07_cel_expressions/router/cel_previous_step_route.py
python cookbook/04_workflows/07_cel_expressions/router/cel_session_state_route.py
python cookbook/04_workflows/07_cel_expressions/router/cel_ternary.py
python cookbook/04_workflows/07_cel_expressions/router/cel_using_step_choices.py
```

- [cel_additional_data_route.py](./cel_additional_data_route.py) Select a message format by passing a route in additional_data. Each route names a step. Compare the same release note formatted as an email, a blog post and a short update.
- [cel_previous_step_route.py](./cel_previous_step_route.py) Choose a support desk from the output of a named classifier. The classifier selects billing, technical support or a fallback. Look for three different follow-up requests.
- [cel_session_state_route.py](./cel_session_state_route.py) Use a session_state preference to switch between brief and detailed reports. The same prompt yields a brief order count and a more detailed delivery report when the style changes.
- [cel_ternary.py](./cel_ternary.py) Choose video or image instructions with a CEL ternary expression. Compare the video and image requests. The selector picks a duration check or a dimensions check.
- [cel_using_step_choices.py](./cel_using_step_choices.py) Choose between short and detailed replies by position in step_choices. Check the printed step names. Reordering the choices would change which one each index selects.
