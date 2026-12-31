# Build a workflow from steps

[Count donated books](sequences/workflow_with_file_input.py) with two Python steps. The first reads a CSV attachment and the second totals its rows by branch. No provider credentials or files on disk are needed.

Run from the repository root in an activated environment with Agno installed.

```bash
python cookbook/04_workflows/01_basic_workflows/sequences/workflow_with_file_input.py
```

Look for 24 books across three branches. Add another row for North and verify that only the book total changes.

## Choose who controls the steps

- [Sequences](sequences/) combine functions, agents and teams. Try parallel checks inside a group or compare session metrics across steps.
- [Custom steps](custom_steps/) use a function or callable object to process data inside a workflow. Pass editorial details alongside the topic.
- [Function workflows](function_workflows/) give a single Python function control over the whole run. Try scheduling posts in batches without a model key.
