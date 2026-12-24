# Coding tools

Try both examples on a temporary sample project. Each script creates its
own files, prints the result and removes the project on exit.

## Inspect the tools locally

Run [02_all_tools.py](02_all_tools.py) from the repository root with `grep` installed.

```bash
.venvs/demo/bin/python cookbook/91_tools/coding_tools/02_all_tools.py
```

The script lists all seven tools, finds the Python file and prints the matching import. The toolkit stays in Python. No model or API key is needed. The temporary project disappears when the script exits.

## Give an agent two tools

Run [01_basic_usage.py](01_basic_usage.py) with `openai` installed and
`OPENAI_API_KEY` set. The sample README goes to OpenAI and requests can
incur charges.

```bash
.venvs/demo/bin/python cookbook/91_tools/coding_tools/01_basic_usage.py
```

The agent can list files and read a README in a temporary project. Look for `python -m pytest tests/`. The agent cannot run the command or edit a file with these tools. Change the command in the sample README and try again.

## Tools

### Core (enabled by default)

| Tool | Description |
|------|-------------|
| `read_file` | Read files with line numbers and pagination |
| `edit_file` | Exact text find-and-replace with unified diff output |
| `write_file` | Create or overwrite files, auto-creates parent dirs |

### Opt-in

| Tool | Description |
|------|-------------|
| `run_shell` | Execute shell commands with timeout and output truncation. Off by default; runs arbitrary commands, so enable only under supervision and never for untrusted input. `restrict_to_base_dir` limits accidental damage but is not a security sandbox. |
| `grep` | Search file contents for a pattern |
| `find` | Search for files by glob pattern |
| `ls` | List directory contents |

Setting `all=True` also enables `run_shell`. The local example only calls
`find` and `grep`. Use explicit tool switches when handing a toolkit to a model.
