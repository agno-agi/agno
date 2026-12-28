# Python and shell cells

Follow the [Code Mode setup and safety guidance](../README.md#before-you-run).
Both examples need `openai` and `OPENAI_API_KEY`. They make paid model calls
and execute generated code with the host process's permissions.

## Compute in Python

Run [fibonacci.py](fibonacci.py) from the repository root.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/01_basics/fibonacci.py
```

The first 200 Fibonacci numbers starting at zero include 67 even values.
The largest has 42 digits. The agent can keep the full list in the kernel
and print only those two statistics. Try changing the length to 100.

## Inspect a directory with Bash

[count_files.py](count_files.py) needs Bash and `python3` on the shell's path.
The agent starts in the Code Mode directory, which contains six Python files.
The working directory does not restrict which files a command can access.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/01_basics/count_files.py
```

Compare the count and Python version with your checkout. Each `%%bash`
cell starts a new subshell, so `cd` and `export` last for one cell. Python's
`os.environ` and IPython's `%cd` affect later cells. Setting `allow_shell=False`
disables this magic. Python still has the process's permissions.
