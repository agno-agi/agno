# Compose learning by hand

Compare these examples with [automatic learning](../00_quickstart/). Configure the machine with its own model and database. Choose which tools, instructions or recalled context the agent receives. Supplying the same machine through `learning=` as well can duplicate the context.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [always_capture.py](always_capture.py)

Capture a profile and preferences with a post-run hook.

```bash
.venvs/demo/bin/python cookbook/15_learning/11_composition/always_capture.py
```

### [learning_tools.py](learning_tools.py)

Give the agent learning tools directly and inspect the resulting context.

```bash
.venvs/demo/bin/python cookbook/15_learning/11_composition/learning_tools.py
```

### [context_block.py](context_block.py)

Add a read-only snapshot of a saved preference to the agent's context.

```bash
.venvs/demo/bin/python cookbook/15_learning/11_composition/context_block.py
```

### [with_filesystem.py](with_filesystem.py)

Combine learning tools and database-backed files with custom instructions.

```bash
.venvs/demo/bin/python cookbook/15_learning/11_composition/with_filesystem.py
```

## Where each piece goes

| LearningMachine method | Agent parameter |
| --- | --- |
| `get_tools(user_id=...)` | `tools` |
| `instructions()` | `instructions` |
| `build_context(user_id=...)` | `additional_context` |
| `capture_hook()` | `post_hooks` |
