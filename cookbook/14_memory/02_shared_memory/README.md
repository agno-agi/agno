# Share preferences across agents and sessions

From the repository root, use the [demo environment](../../../scripts/demo_setup.sh)
and set `OPENAI_API_KEY`. These examples send sample conversations and memories
to OpenAI. Extracting facts can incur additional charges. Each file-backed run
creates new profile IDs and leaves previous records in SQLite under `tmp/`.

## One user, two agents

[research_preferences.py](research_preferences.py) gives both agents the same
user ID. The interviewer saves a reading preference and the researcher sends a
query to a web search provider. Check which facts the researcher can see.

[shared_trip_plan.py](shared_trip_plan.py) also shares a session ID. The editor
uses the planner's suggestions and the planner summarizes their final choice.

```bash
python cookbook/14_memory/02_shared_memory/research_preferences.py
python cookbook/14_memory/02_shared_memory/shared_trip_plan.py
```

## Three users, one agent

[user_profiles.py](user_profiles.py) asks the same question on behalf of three users in fresh
sessions. Compare the profile printed beside each answer. [concurrent_profiles.py](concurrent_profiles.py)
runs these conversations concurrently while keeping each user's turns in order.
Change one hobby and check which recommendations change.

```bash
python cookbook/14_memory/02_shared_memory/user_profiles.py
python cookbook/14_memory/02_shared_memory/concurrent_profiles.py
```
