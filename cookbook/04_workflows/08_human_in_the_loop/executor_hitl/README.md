# Review a tool inside a workflow

Set `OPENAI_API_KEY` in your environment. Model calls may incur charges. Each example keeps the run in temporary SQLite storage only until the script exits. For confirmation prompts, inspect the arguments and type `y` to allow the tool. Press Enter to decline. The agent can still respond after a refusal. Use only fictional data.

Run from the repository root in an active Python environment. Start with [a weather lookup](agent_confirmation.py). Only an approved call prints `Checking sample weather`.

```bash
uv pip install -U "agno[sqlite]" openai
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_confirmation.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_confirmation_stream.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/team_in_step.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_confirmation_in_condition_step.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_confirmation_in_loop_step.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_confirmation_in_steps_container.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_confirmation_in_router_step.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/agent_user_input_step.py
python cookbook/04_workflows/08_human_in_the_loop/executor_hitl/executor_continued_event.py
```

- [agent_confirmation_stream.py](./agent_confirmation_stream.py) Approve a sample weather lookup inside a streaming workflow step. Look for `StepExecutorPaused` before reviewing the lookup and `StepExecutorContinued` when the workflow resumes.
- [team_in_step.py](./team_in_step.py) Decide whether a delegated team member may use the sample weather tool. The team delegates a Tokyo lookup to a member. Review the member’s requested tool call before the team completes its report.
- [agent_confirmation_in_condition_step.py](./agent_confirmation_in_condition_step.py) Compare the quick branch with an approval inside the detailed branch. Run again with `--quick` to see the order total without requesting a review or calling the model.
- [agent_confirmation_in_loop_step.py](./agent_confirmation_in_loop_step.py) Review a tool call inside one iteration of a batch workflow. The loop handles one batch. Approving its inspection allows the agent to read a fictional data quality result before the final report.
- [agent_confirmation_in_steps_container.py](./agent_confirmation_in_steps_container.py) Resume a paused tool inside a group of steps and finish the report. The group ends at the review step. Formatting runs directly after that group so the resumed workflow includes `Catalog note` in its report.
- [agent_confirmation_in_router_step.py](./agent_confirmation_in_router_step.py) Resume a routed analysis after approving the selected agent’s tool. Run again with `--quick` to select the local 17-order summary without calling the model.
- [agent_user_input_step.py](./agent_user_input_step.py) Supply a missing recipient before a tool prints a local payment preview. Enter a fictional recipient such as Lee or press Enter to cancel. The name is sent to the model if you continue. The tool only prints a preview and cannot move money.
- [executor_continued_event.py](./executor_continued_event.py) Watch StepExecutorContinued identify the executor resuming a weather lookup. Watch the resumed event print the step and executor names before the weather result.
