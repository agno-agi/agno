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

## Work without a Goal

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/work_without_a_goal.py
```

The typo goes into the Default Project. The Windows guide has a Project
of its own. Both appear under work without a Goal. The Python version
check inherits its Project's Goal. Try leaving `goal_id` out of the audit
Project and check the two lists again.

## Hand off test results

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/task_handoff.py
```

The reviewer needs the earlier task's handoff note and the actual test
results. Attaching a task includes `handoff.md` and lists the other
filenames. Attach `checks.md` separately to include its contents.

The script prints the saved references and reads the notes locally.
Change the test result and rerun to see the updated text. Both examples
use temporary SQLite and require no model.
