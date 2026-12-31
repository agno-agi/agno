# Inspect a live kernel without a model

Follow the [Code Mode setup and safety guidance](../README.md#before-you-run).
Run this command from the repository root.

[run_cells.py](run_cells.py) uses fixed Python cells.
It needs no API key. It starts a local kernel and shuts it down in `finally`.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/00_quickstart/run_cells.py
```

`run` returns a cell's result and captured output. `variables` lists names
and types. `value` brings the readings back into the host process using
`dill`. Look for the mean of `3.875` again after the deliberate division
by zero. Try changing the readings and inspecting the new result.
Async callers can use `arun`, `avariables`, `avalue` and `ashutdown`.

Next, let an agent [choose the cells to run](../01_basics/).
