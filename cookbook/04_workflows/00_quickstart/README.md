# Prepare a release

Run the commands from the repository root in an activated environment. Start with Python functions, then try the same release with an agent choosing what to publish.

## Make a checklist without an API key

[Group three steps](release_checklist.py) to split the task list, remove duplicates in order and add checkboxes. Try adding a second “Publish notes” to the input. The output should still have three tasks.

```bash
uv pip install -e libs/agno
python cookbook/04_workflows/00_quickstart/release_checklist.py
python cookbook/04_workflows/00_quickstart/release_checklist.py --async
```

## Give one agent’s output to another

[Write release notes](release_notes.py) from three commit messages. The first agent selects changes customers will notice. The writer receives that selection. Look for CSV export and the search fix. The test fixture change should drop out.

Set `OPENAI_API_KEY` privately before running this example or the next one. Both make paid model requests.

```bash
uv pip install openai
python cookbook/04_workflows/00_quickstart/release_notes.py
```

## Filter the input in Python

[Keep only public changes](filter_changes.py) before calling the writer. A final Python step adds the heading. Change one `public:` line to `internal:` and inspect what reaches the writer.

```bash
python cookbook/04_workflows/00_quickstart/filter_changes.py
python cookbook/04_workflows/00_quickstart/filter_changes.py --async --stream
```

The flags also work separately. With `--stream`, follow the start and completion of each step. Continue to [custom workflow steps](../01_basic_workflows/custom_steps/) to pass metadata alongside the input.
