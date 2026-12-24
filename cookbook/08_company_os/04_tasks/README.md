# Follow an installation guide task

Run from the repository root with Agno and SQLAlchemy installed. This example
uses temporary SQLite and needs no API key. The writer is registered to accept
the assignment. The script records status changes without running the agent.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/manage_tasks.py
```

Follow Alice’s task from `backlog` to `ready`, `in_progress`, `in_review`
and `done`. The last line shows just her completed work. Try changing
`status="done"` to `status="in_review"` in the final query.

Accepting a task freezes its brief and executor. To change the brief, move
the task back to `backlog`, call `update_task` and accept it again.

The batch runner skips files that construct an agent in local mode.
Run the command above to see this example.
