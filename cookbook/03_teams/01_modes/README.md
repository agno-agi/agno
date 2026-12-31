# Choose a team mode

Start with [coordinate](coordinate/) to give different tasks to a researcher and a writer. Choose [route](route/) when one specialist should answer directly. Try [broadcast](broadcast/) for independent reactions to the same question. Use [tasks](tasks/) to track assignments and dependencies across several steps.

The leader decides whether to delegate. A prompt can suggest an order or a member. Inspect the actual calls to see what happened.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges.

```bash
uv pip install -e libs/agno openai
```

### [Watch tasks change state](tasks/live_task_list.py)

Maintain a live task list from creation and status events. Watch each task ID move from pending through in progress to completed. Compare the live list with the final snapshot.

```bash
python cookbook/03_teams/01_modes/tasks/live_task_list.py
```

For iteration and tool events, see [the task event stream](tasks/streaming_events.py). For team and member streams, see [team streaming](../07_streaming/).
