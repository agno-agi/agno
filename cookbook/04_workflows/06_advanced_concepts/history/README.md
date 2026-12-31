# Workflow history

Use fictional questions. All six scripts call OpenAI and may incur charges. Each keeps history in memory until you enter `exit`.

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

## Choose a workflow and compare turns

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges.

[multi_purpose_cli.py](multi_purpose_cli.py) · Choose `support`, `workshop` or `tutor`. Try `tutor` and ask for a practice task on Python lists. Then ask `What should I do next?` Type `exit` to clear the in-memory conversation.

```bash
python cookbook/04_workflows/06_advanced_concepts/history/multi_purpose_cli.py tutor
```

[weekly_meals.py](weekly_meals.py) · The Python step prints the previous meals before making a new suggestion. Check whether the second meal uses rice and respects the vegetarian preference. The function and agent both look back up to two runs.

```bash
python cookbook/04_workflows/06_advanced_concepts/history/weekly_meals.py
```
