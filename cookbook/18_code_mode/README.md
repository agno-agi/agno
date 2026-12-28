# Code Mode

Keep Python variables, functions and imports alive across turns in one IPython
kernel. An agent can call a toolkit inside a cell, work with the result and
print just the conclusion. CodeMode limits cell output. For ordinary tool
calls, see [result offloading](../02_agents/20_result_offloading/).

## Before you run

**CodeMode can execute arbitrary Python and shell commands with the permissions
of the host process.** Run these examples under trusted supervision or in an
isolated container with only the files and credentials you need. The kernel
inherits the process environment. Neither the working directory nor disabling
`%%bash` with `allow_shell=False` provides isolation.

Use Python 3.10 or later and allow IPython to open local loopback sockets.
From the repository root, set up the [demo environment](../../scripts/demo_setup.sh)
and add the Code Mode dependencies.

```bash
uv pip install --python .venvs/demo/bin/python -e './libs/agno[code]'
```

Start with the [quickstart](00_quickstart/).
It executes fixed cells without a model or API key.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/00_quickstart/run_cells.py
```

Look for eight readings and a mean of `3.875`. A deliberate division by zero
returns a traceback. The next cell can still read the mean. Change one reading
in [run_cells.py](00_quickstart/run_cells.py) to see how the result changes.

## Try an agent

The remaining examples require the OpenAI Python package and `OPENAI_API_KEY`.
They make paid model calls and execute model-generated code.

- [Basics](01_basics/) covers Python calculations and Bash cells.
- [Tools in code](02_tools_in_code/) calls an inventory toolkit and appends a durable note.
- [Persistence](03_persistence/) saves variables in SQLite and restores them in a new kernel.

## Protect sessions and snapshots

**Restoring a snapshot can execute code before the next model call.** CodeMode
uses `dill` to deserialize saved variables. Restore only from a trusted store.
Keep snapshots in a private namespace. A writer with access to
`kernel/<session>/vars/*.b64`, including a writable filesystem tool, could
replace a variable with a payload that runs on resume.

A session's live kernel and snapshot belong to the user who created it.
A different `user_id` cannot reuse that session. IDs are compared as text,
so `42` and `"42"` match. A run without a user ID can share a session by ID
and retains its recorded owner. Supply authenticated user IDs consistently
and avoid reusing session IDs across users.
