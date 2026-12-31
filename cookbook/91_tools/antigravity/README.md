# Antigravity tools

## Download a workspace snapshot

Set `GEMINI_API_KEY` for a Google project with [Managed Agents access](https://ai.google.dev/gemini-api/docs/managed-agents-quickstart). This example starts a new remote task. Google can charge for its work and retain remote files. Use a demo account without sensitive data.

Run [the snapshot example](antigravity_snapshot_tools.py) from the repository root.

```bash
python -m pip install agno
python cookbook/91_tools/antigravity/antigravity_snapshot_tools.py
```

The toolkit asks a hosted agent to write two files. It stores the workspace ID in the Agno agent's session state. Passing `environment_id="current"` selects that same workspace for download. Python chooses the output path.

Look for `notes.txt` and `summary.md` in the snapshot. The script previews up to ten entries without extracting them and prints a new archive path. Treat the archive as untrusted. Remove your local copy when you finish. Remote files can remain after the script exits.

## Inspect and delegate

Install `agno` and set `GEMINI_API_KEY` for a disposable project with [Managed Agents access](https://ai.google.dev/gemini-api/docs/managed-agents-quickstart). The two scripts call the toolkit directly. Neither needs a second model key. Run each command from the repository root.

- [List custom agents](antigravity_agents_crud_tools.py) reads one response page and prints names. The example uses only the read operation of the Agents API. It does not invoke or change any definition.
- [Delegate research](antigravity_tools.py) previews a fixed Python release notes task. Add `--run` to start a billable remote workspace. The hosted agent can search, run code and write files. A prompt cannot enforce restrictions on the hosted environment. Use only public inputs.

```bash
python cookbook/91_tools/antigravity/antigravity_agents_crud_tools.py
python cookbook/91_tools/antigravity/antigravity_tools.py
```

The toolkit caches workspace and interaction IDs in the calling agent's session state. A new process starts fresh. Check the project for remaining remote resources after the task.

## Register a directory

[Start from a directory](antigravity_directory_tools.py) uploads files and registers a remote agent. Also install `pyyaml google-genai` and set `GOOGLE_API_KEY` for the outer Gemini model. Inspect every file before uploading. Check model availability and charges for your project.
