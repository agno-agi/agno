# Call tools in a cell

Follow the [Code Mode setup and safety guidance](../README.md#before-you-run).
Both scripts need `openai` and `OPENAI_API_KEY`, make paid model calls and
execute generated code. Run them from the repository root.

## Count inventory

[InventoryTools](count_inventory.py) exposes the handle `inventory` because CodeMode
removes the trailing `_tools` from `inventory_tools`. The agent can await
`inventory.list_parts()` and loop over `inventory.stock_level(part)` in
the same cell, even though both methods are synchronous.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/02_tools_in_code/count_inventory.py
```

Look for 197 units in total and one missing part, the flange. Change the
flange stock to 10 and run again to see both answers change.

## Append a note

[append_statistics.py](append_statistics.py) also needs SQLAlchemy. It uses SQLite
at `tmp/code_mode.db` for agent sessions and stores `stats/summary.md` in the
`notes` namespace. A second run appends another line to the same note. Keep
this writable namespace separate from [kernel snapshots](../03_persistence/).

```bash
.venvs/demo/bin/python cookbook/18_code_mode/02_tools_in_code/append_statistics.py
```

The agent should report the line it wrote through the `filesystem` handle.
The mean is about 16.14 and the population standard deviation is about 7.40.

## How tool calls work

A toolkit passed to `CodeMode(tools=[...])` becomes available inside the
kernel. Tool hooks and result caching still apply to each call. Agent hooks
wrap the entire `execute` cell, which counts once toward `tool_call_limit`.
A cell cannot pause an agent run. Tools requiring confirmation, user input,
external execution or approval must be called outside the cell.

CodeMode manages connections for toolkits such as MCPTools. Async connections
open on the first cell. Calls run on the agent's event loop. Connections
you opened yourself stay under your control. A tool named `get-forecast`
becomes `get_forecast` in Python and retains its original name on the wire.
If binding fails, accessing the handle raises a `RuntimeError` with the
toolkit name and underlying error.
