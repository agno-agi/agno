# Namespaces

Give each user a separate set of files or let two agents work from a shared log. The examples all use one database per script.

Literal namespace segments are lowercased. The `{user_id}` placeholder preserves case when bound to a trusted ID, so `Alice` and `alice` get distinct files. The custom factory chooses a tier and leaves that placeholder in the namespace for the framework to resolve. Use an authenticated identity for the run in a deployed app.

## Files

- `basic.py`: the declarative common case, `namespace="assistant/{user_id}"`. One agent serves alice and bob with fully isolated files, and an anonymous run fails closed instead of collapsing into a shared store.
- `custom_factory.py`: the escape hatch for arbitrary policy. A callable tool factory builds the FileSystem from `run_context`, and here VIP users get their own tier of namespaces.
- `shared_namespace.py`: two agents share files by attaching the same namespace name. The producer writes, and the consumer attaches with `tools(read_only=True)` plus `instructions(read_only=True)`, which gives it three read tools and no way to write.

## When to use

- Any user-facing agent that keeps working state. Use a template or enable `user_scoped=True` to partition a static namespace by user.
- Role- or tenant-based scoping beyond a single placeholder: `custom_factory.py`.
- One agent producing records that another agent consults: `shared_namespace.py`.
- For the single-tenant basics first, see [`01_getting_started/`](../01_getting_started/). To inspect any of these namespaces from a script, see [`05_operations/`](../05_operations/).

## Run

From the repository root, install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Agent runs send sample content to OpenAI and can incur charges. The files remain under `tmp/` for inspection.

```bash
python cookbook/13_filesystem/04_namespaces/basic.py
python cookbook/13_filesystem/04_namespaces/custom_factory.py
python cookbook/13_filesystem/04_namespaces/shared_namespace.py
```

Add carol to `VIP_USERS` and use the VIP namespace when reading her case back.
