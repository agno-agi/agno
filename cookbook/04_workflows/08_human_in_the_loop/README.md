# Pause a workflow for human review

Run a support report twice. Enter `y` to compare 40 open tickets with 30. Press Enter on the next run to skip the calculation. Both runs finish with a report.

From the repository root with an activated environment, run

```bash
uv pip install -e libs/agno sqlalchemy
python cookbook/04_workflows/08_human_in_the_loop/confirmation/basic_step_confirmation.py
```

The [ticket example](confirmation/basic_step_confirmation.py) uses local Python steps and temporary SQLite storage. No API key is needed. When a run pauses, inspect its pending requirements, record a decision and pass that same run to `workflow.continue_run()`. A second decision may pause the workflow again. Check the final status before using the result.

## Choose where to pause

| Section | Try this |
| --- | --- |
| [Confirmation](confirmation/) | Approve a step before it runs. Compare a regular function with a decorated function. |
| [Step groups](steps/) | Use one decision to run or skip a group of survey calculations. |
| [Conditions](condition/) | Choose an alternate branch, skip it or stop entirely. |
| [Decision trees](decision_tree/) | Decide what to calculate, then choose how to present it. |
| [Loops](loop/) | Approve a batch job once or review successive drafts. |
| [Routers](router/) | Select one route, several edits or a group of steps. |
| [User input](user_input/) | Supply a batch size or choose the length of a response. |
| [Output review](output_review/) | Approve, replace or revise a draft before handing it to the next step. |
| [Errors](error/) | Retry a failed lookup or complete the report without it. |
| [Timeouts](timeout/) | Resume after a deadline and compare automatic approval with skipping. |
| [Agent and team tools](executor_hitl/) | Review a tool call requested by a workflow step. |
| [Step and tool review](dual_level_hitl/) | Approve a step and the tool it requests separately. |

The section guides identify examples that call model providers. Set the required keys privately and use fictional inputs. Calls for a draft, a revision or a tool decision can each incur charges. Email and booking examples print previews.
