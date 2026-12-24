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

## Other examples

The examples below use an outer Gemini model. Also install `google-genai` and set `GOOGLE_API_KEY` for the model. Requests and remote execution can incur charges. Check the requested model is available to your project.

- [Delegate a task](antigravity_tools.py) to a hosted agent.
- [Start from a directory](antigravity_directory_tools.py) to register a remote agent from local files. Install `pyyaml` and inspect all files before uploading.
- [Manage an agent](antigravity_agents_crud_tools.py) can create, run and delete a remote agent. Only use a disposable project with no existing agents to protect.
