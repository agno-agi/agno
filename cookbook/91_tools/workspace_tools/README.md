# Workspace

Give the agent only the file operations it needs. By default it can read, list and search. It pauses for approval before writing, editing, moving or deleting files, or running shell commands.

Workspace checks paths against its root. A shell command runs with the host process's permissions. Both examples below leave shell access disabled.

## Run the examples

Install `openai` and `sqlalchemy`, then set `OPENAI_API_KEY`. Both examples make paid model requests and send sample file contents to OpenAI. Temporary files and the confirmation example's SQLite database are removed on exit.

```shell
python cookbook/91_tools/workspace_tools/basic_usage.py
python cookbook/91_tools/workspace_tools/workspace_tools_with_confirmation.py
```

- [Write a summary](basic_usage.py) lets the agent read, write and list files. Check the printed notes for the workshop time and what to bring.
- [Confirm an edit](workspace_tools_with_confirmation.py) lets the agent read the draft and ask permission to edit it. Inspect the proposed change and enter `y` to apply it. Rerun and press Enter to decline. Compare the final drafts.

## Quick reference

```python
from agno.tools.workspace import Workspace

# Default: reads auto-pass, writes/edits/moves/deletes/shell require confirmation.
tools = [Workspace(".")]

# Allow reads, request confirmation for edits and leave other tools out:
tools = [
    Workspace(
        ".",
        allowed=["read"],
        confirm=["edit"],
    )
]

# Read-only:
tools = [Workspace(".", allowed=["read", "list", "search"])]

# Defensive: also block writes-to-files-the-agent-hasn't-read:
tools = [Workspace(".", require_read_before_write=True)]
```

## Permission model

`allowed` and `confirm` are mutually exclusive partitions of short
aliases. An alias in `allowed` runs silently, an alias in `confirm`
requires approval, an alias in neither isn't registered, and an alias in both
raises `ValueError`. The full alias mapping:

| Alias    | Registered tool name | What it does                            |
| -------- | -------------------- | --------------------------------------- |
| `read`   | `read_file`          | Read a file (line-numbered, optional range) |
| `list`   | `list_files`         | List a directory (optional glob, optional recursive with `max_depth`) |
| `search` | `search_content`     | Recursive content grep                  |
| `write`  | `write_file`         | Create or overwrite a file (atomic)     |
| `edit`   | `edit_file`          | Replace a substring (with `replace_all`)|
| `move`   | `move_file`          | Move or rename a file                   |
| `delete` | `delete_file`        | Delete a file                           |
| `shell`  | `run_command`        | Run a shell command in `root`           |

The aliases keep snippets compact; the registered tool names stay descriptive
so the LLM tool spec is self-explanatory.

## Notable behaviors

- **`read_file` returns line-numbered output** (`cat -n` style). Numbers reflect
  actual file lines, so the agent can chain into `edit_file` precisely.
- **`list_files` returns rich entries**: each is `{path, type, size}`. Use
  `recursive=True` (default `max_depth=3`) to walk the tree.
- **`edit_file` defaults to unique-or-fail**, with `replace_all=True` for renames.
- **`write_file` is atomic** — writes to `<file>.tmp`, then `os.replace`.
- **`run_command` strips ANSI codes** and tails to the last 100 lines (configurable).
- **`require_read_before_write=True`** (opt-in) blocks `write_file` / `edit_file` /
  `move_file` / `delete_file` on existing files until the agent has read them
  this session. Catches the "agent hallucinated the file's contents" bug.
- **`exclude_patterns` is an access boundary, not just a listing filter.** A path
  is excluded when any component of the path as written, or of the file it
  resolves to, matches a pattern (`.env*`, `*.env`, `.git`, `.venv`,
  `node_modules`, ...). Excluded paths are hidden from `list_files` /
  `search_content` and refused by `read_file`, `write_file`, `edit_file`,
  `move_file` (either end), and `delete_file` with
  `Error: <argument> is excluded from this workspace: <path>`. On a
  case-insensitive filesystem (macOS and Windows defaults) patterns match
  case-insensitively, so `.ENV` is refused there. Each pattern matches one path
  component; `dist/` raises `ValueError`, use `dist`. `run_command` is a process,
  not a path, and is outside this boundary; gate it with `confirm`.
- **`allow_paths=[...]`** names workspace-relative files or directories that stay
  visible and reachable even when they match an exclude pattern. Entries are
  literal paths. A directory entry covers the files beneath it, and exclude
  patterns still apply beneath the entry: `allow_paths=["build"]` reaches
  `build/index.html` but not `build/.env`.

```python
# Let the agent write the committed template while the real .env stays refused.
tools = [Workspace(".", allow_paths=[".env.example"])]
```

## [Allow one sample file](allow_one_file.py)

Run this example without an API key. It creates two fictional profiles under a temporary root. The default workspace refuses both paths named `credentials.json`. A read-only workspace with one exact exception can read the workshop profile. The second file stays excluded. Remove the exception and compare the output. Keep real secrets outside the workspace.

```bash
uv pip install agno
python cookbook/91_tools/workspace_tools/allow_one_file.py
```
