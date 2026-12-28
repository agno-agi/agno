# DynamoDB

Install `boto3`. Use an AWS profile or role for a disposable account and set `STORAGE_AWS_REGION`. The client can create and write DynamoDB tables, including `cookbook_sessions` and `cookbook_runs`. AWS charges can apply.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The two-step workflow needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/dynamodb/dynamo_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [dynamo_for_agent.py](dynamo_for_agent.py) — Recall a travel plan across two calls and read its session from DynamoDB.
- [dynamo_for_team.py](dynamo_for_team.py) — Save a structured team briefing in DynamoDB and read the session back.
- [dynamo_for_workflow.py](dynamo_for_workflow.py) — Run a two-step content planner and read the workflow session from DynamoDB.
