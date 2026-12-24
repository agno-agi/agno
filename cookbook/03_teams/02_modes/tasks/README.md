# Track work in tasks mode

Start with the article pipeline. Then compare three independent reviews with a report that depends on earlier work. Watch the task IDs and results as the leader plans and assigns the work.

Create dependent tasks after their prerequisites complete. A task created too early can stay blocked even after a prerequisite finishes. Put the completed task IDs in `depends_on` and the relevant findings in the description. Check individual statuses before trusting the final summary. The model can choose a different order.

`max_iterations` limits the number of planning iterations. A single iteration can involve multiple member calls.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges. Only the web lookup needs `ddgs`. The session example keeps its data in memory while the process runs.

```bash
uv pip install -e libs/agno openai ddgs
```

### [01_basic.py](01_basic.py)

Hand an outline to a writer and the resulting draft to an editor. Watch the outline become a draft and then an edited article. Change the audience.

```bash
python cookbook/03_teams/02_modes/tasks/01_basic.py
```

### [02_parallel.py](02_parallel.py)

Run three independent reviews of one architecture in parallel. Watch for a single parallel call with three task IDs. Try a design with a queue.

```bash
python cookbook/03_teams/02_modes/tasks/02_parallel.py
```

### [03_dependencies.py](03_dependencies.py)

Link three tasks with completed prerequisites and pass the results forward. Trace the IDs and the data. Solar supplied 25% and then 50%. Try changing demand while holding generation fixed.

```bash
python cookbook/03_teams/02_modes/tasks/03_dependencies.py
```

### [04_basic_task_mode.py](04_basic_task_mode.py)

Let the leader plan a briefing and use a critic to improve it. Compare the draft and the critique. Try asking for a briefing for engineers.

```bash
python cookbook/03_teams/02_modes/tasks/04_basic_task_mode.py
```

### [05_parallel_tasks.py](05_parallel_tasks.py)

Inspect which parallel estimates reached a pilot decision. Compare the three task statuses with the final recommendation. Change demand to 18 sessions and check the effect of the outage.

```bash
python cookbook/03_teams/02_modes/tasks/05_parallel_tasks.py
```

### [06_task_mode_with_tools.py](06_task_mode_with_tools.py)

Pass a source URL from a web search task to a summarizer. Follow the URL into the final answer. Try another feature from the same module.

```bash
python cookbook/03_teams/02_modes/tasks/06_task_mode_with_tools.py
```

### [07_async_task_mode.py](07_async_task_mode.py)

Await a team's plan, draft and review without blocking the caller. Inspect the content returned by `await team.arun(...)`. Try a different job role.

```bash
python cookbook/03_teams/02_modes/tasks/07_async_task_mode.py
```

### [08_dependency_chain.py](08_dependency_chain.py)

Collect three completed prerequisites for a launch plan. Look for three prerequisite IDs on the last task. Try changing the customer problem.

```bash
python cookbook/03_teams/02_modes/tasks/08_dependency_chain.py
```

### [09_custom_tools.py](09_custom_tools.py)

Delegate two calculations to members with different Python tools. Check the two calculator calls. Expect $1,127.16 and $100 per month. Try a nonzero loan rate.

```bash
python cookbook/03_teams/02_modes/tasks/09_custom_tools.py
```

### [10_multi_run_session.py](10_multi_run_session.py)

Refer to a previous task result in a second run of the same session. The second prompt omits the project name and team size. Check whether the recommendation uses both. Restart to clear the in-memory history.

```bash
python cookbook/03_teams/02_modes/tasks/10_multi_run_session.py
```

### [11_streaming_events.py](11_streaming_events.py)

Trace task iterations, tool calls and the leader's streamed text. Compare the number of tasks with the number of iterations. One iteration can contain several tool calls.

```bash
python cookbook/03_teams/02_modes/tasks/11_streaming_events.py
```

Watch individual states change in the [live task list](../tasks_stream.py).
