# Track work in tasks mode

Start with the article pipeline. Then compare three independent reviews with a report that depends on earlier work. Watch the task IDs and results as the leader plans and assigns the work.

Create dependent tasks after their prerequisites complete. A task created too early can stay blocked even after a prerequisite finishes. Put the completed task IDs in `depends_on` and the relevant findings in the description. Check individual statuses before trusting the final summary. The model can choose a different order.

`max_iterations` limits the number of planning iterations. A single iteration can involve multiple member calls.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges. Only the web lookup needs `ddgs`. The session example keeps its data in memory while the process runs.

```bash
uv pip install -e libs/agno openai ddgs
```

### [edit_an_article.py](edit_an_article.py)

Hand an outline to a writer and the resulting draft to an editor. Watch the outline become a draft and then an edited article. Change the audience.

```bash
python cookbook/03_teams/01_modes/tasks/edit_an_article.py
```

### [parallel_reviews.py](parallel_reviews.py)

Run three independent reviews of one architecture in parallel. Watch for a single parallel call with three task IDs. Try a design with a queue.

```bash
python cookbook/03_teams/01_modes/tasks/parallel_reviews.py
```

### [energy_report.py](energy_report.py)

Link three tasks with completed prerequisites and pass the results forward. Trace the IDs and the data. Solar supplied 25% and then 50%. Try changing demand while holding generation fixed.

```bash
python cookbook/03_teams/01_modes/tasks/energy_report.py
```

### [revise_a_briefing.py](revise_a_briefing.py)

Let the leader plan a briefing and use a critic to improve it. Compare the draft and the critique. Try asking for a briefing for engineers.

```bash
python cookbook/03_teams/01_modes/tasks/revise_a_briefing.py
```

### [pilot_decision.py](pilot_decision.py)

Inspect which parallel estimates reached a pilot decision. Compare the three task statuses with the final recommendation. Change demand to 18 sessions and check the effect of the outage.

```bash
python cookbook/03_teams/01_modes/tasks/pilot_decision.py
```

### [task_mode_with_tools.py](task_mode_with_tools.py)

Pass a source URL from a web search task to a summarizer. Follow the URL into the final answer. Try another feature from the same module.

```bash
python cookbook/03_teams/01_modes/tasks/task_mode_with_tools.py
```

### [async_task_mode.py](async_task_mode.py)

Await a team's plan, draft and review without blocking the caller. Inspect the content returned by `await team.arun(...)`. Try a different job role.

```bash
python cookbook/03_teams/01_modes/tasks/async_task_mode.py
```

### [dependency_chain.py](dependency_chain.py)

Collect three completed prerequisites for a launch plan. Look for three prerequisite IDs on the last task. Try changing the customer problem.

```bash
python cookbook/03_teams/01_modes/tasks/dependency_chain.py
```

### [custom_tools.py](custom_tools.py)

Delegate two calculations to members with different Python tools. Check the two calculator calls. Expect $1,127.16 and $100 per month. Try a nonzero loan rate.

```bash
python cookbook/03_teams/01_modes/tasks/custom_tools.py
```

### [multi_run_session.py](multi_run_session.py)

Refer to a previous task result in a second run of the same session. The second prompt omits the project name and team size. Check whether the recommendation uses both. Restart to clear the in-memory history.

```bash
python cookbook/03_teams/01_modes/tasks/multi_run_session.py
```

### [streaming_events.py](streaming_events.py)

Trace task iterations, tool calls and the leader's streamed text. Compare the number of tasks with the number of iterations. One iteration can contain several tool calls.

```bash
python cookbook/03_teams/01_modes/tasks/streaming_events.py
```

Watch individual states change in the [live task list](live_task_list.py).

### [plan_and_test.py](plan_and_test.py)

Watch Engineer finish before the QA task is created. Look for a test just outside the 30-second window. This example can make several model calls.

```bash
python cookbook/03_teams/01_modes/tasks/plan_and_test.py
```

### [live_task_list.py](live_task_list.py)

Print a live list as each task changes state. Compare it with the final snapshot and check that the invitation follows the research.

```bash
python cookbook/03_teams/01_modes/tasks/live_task_list.py
```
