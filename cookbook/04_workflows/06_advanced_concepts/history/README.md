# Workflow history

Use fictional questions. All four scripts call OpenAI and may incur charges. Each keeps history in memory until you enter `exit`.

Run from the repository root in an active environment. Install the dependencies below and set `OPENAI_API_KEY` before running a model example.

```bash
uv pip install -U agno openai
```

## Ask a tutor follow-up questions

Try `What is a Python list?` and then `How do I add an item?` The tutor sees the last three runs. Enter `exit` to stop.

```bash
python cookbook/04_workflows/06_advanced_concepts/history/continuous_execution.py
```

## Choose a new angle for a repeat topic

Enter `Python generators` twice. `choose_angle` looks for a matching topic in the last five runs and sends the earlier draft to the writer on a match. Type `exit` to finish.

```bash
python cookbook/04_workflows/06_advanced_concepts/history/history_in_function.py
```

## Carry context across support specialists

Start with `Login error on my Plus plan` and then ask `Can I get a refund for that plan?` The router switches from technical support to billing. Each specialist can read the conversation. Enter `exit` to stop.

```bash
python cookbook/04_workflows/06_advanced_concepts/history/intent_routing_with_history.py
```

## Limit history to selected steps

Try a vegetarian dinner request and then ask about rice. Both agents see the earlier request. Run again with `--newsletter` and enter two topics. Only the editor sees the previous issue. Enter `exit` to stop.

```bash
python cookbook/04_workflows/06_advanced_concepts/history/step_history.py
python cookbook/04_workflows/06_advanced_concepts/history/step_history.py --newsletter
```
