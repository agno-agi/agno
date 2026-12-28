# Choose who can access a file

Each example uses one database. The namespace determines which files the agent
can see. Bind `user_id` to the authenticated user in a deployed application.

- [user_work_logs.py](user_work_logs.py) uses `assistant/{user_id}` to separate Alice and Bob's files. Try reading without a user ID and look for the tool error.
- [custom_factory.py](custom_factory.py) chooses a support tier from the run context. Add Carol to `VIP_USERS` and switch the final lookup to the VIP namespace.
- [shared_namespace.py](shared_namespace.py) shares a decision log. The reader uses both `tools(read_only=True)` and `instructions(read_only=True)`.

Literal namespace segments are lowercased. The `{user_id}` placeholder retains
case, so `Alice` and `alice` get distinct files. For a static namespace, you
can also use `user_scoped=True` to partition files by user.

## Run

Install `agno`, `openai` and `sqlalchemy`, set `OPENAI_API_KEY` and run from the repository root. The examples send sample data to OpenAI and can incur charges. Look under `tmp/` for the SQLite files.

```bash
python cookbook/13_filesystem/04_namespaces/user_work_logs.py
python cookbook/13_filesystem/04_namespaces/custom_factory.py
python cookbook/13_filesystem/04_namespaces/shared_namespace.py
```
