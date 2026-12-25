# Review both the workflow and its tools

Start with [01_step_confirmation_and_tool_confirmation.py](./01_step_confirmation_and_tool_confirmation.py) for a step gate followed by an alert preview.

Run one example from the repository root with `OPENAI_API_KEY` set. Model requests can incur charges. Use fictional inputs because the model receives the task and review context. The SQLite database lasts only until the script exits.

```bash
uv pip install -U "agno[sqlite]" openai
```

Watch the stream stop at each decision. At a tool prompt, inspect the proposed arguments. Type `y` to run the local tool or press Enter to decline it. Declining one call still lets the model respond and later steps can request their own reviews. The model may also answer without requesting a tool.

The condition and both routers prepare a brief first. A separate step reviews the tool call so that each branch resumes the same agent.

## [Collect a destination and review a tool call](./02_step_user_input_and_tool_confirmation.py)

Enter `Kyoto` as the destination. Check the proposed city before approving the preview. A blank destination stops the script before a model call.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/02_step_user_input_and_tool_confirmation.py
```

## [Choose a branch before reviewing a tool call](./03_condition_and_tool_confirmation.py)

Type `y` for production or press Enter for staging. The condition produces a brief for the chosen environment. The next step can ask to preview it. Neither choice deploys a service.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/03_condition_and_tool_confirmation.py
```

## [Pick a route and review the preview](./04_router_selection_and_tool_confirmation.py)

Choose `email`, `sms` or `slack`. The router prepares a brief for that channel. Check the channel and text before approving the local preview. No message is sent.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/04_router_selection_and_tool_confirmation.py
```

## [Review a tool call and the resulting report](./05_output_review_and_tool_confirmation.py)

Review the request for a sample activity count, then inspect the draft. Type `a` to accept, `e` to replace the text or `r` to request a revision. A revision can trigger a fresh tool review. A blank decision or a third revision request discards the draft.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/05_output_review_and_tool_confirmation.py
```

## [Confirm a writing loop and review the preview](./06_loop_confirmation_and_tool_confirmation.py)

Enter `y` to start the writing loop. Press Enter to cancel before any model request. This example uses a single pass because resuming a paused tool can end the loop. The second decision controls the local preview.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/06_loop_confirmation_and_tool_confirmation.py
```

## [Confirm automatic routing before reviewing a tool](./07_router_confirmation_and_tool_confirmation.py)

Type `y` to let the router select a service action. Then review the proposed preview. Run again with `--action scale` to switch from a restart to a scale request. Neither action changes a service.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/07_router_confirmation_and_tool_confirmation.py
```

## [Review a project plan across several steps](./09_multi_step_mixed_hitl.py)

Try `Garden` and `Plan a small park`. Confirm planning, then review each proposed call separately. Type `a` to accept the final text, `e` to edit or `r` to ask for a revision. A blank decision or a third revision request discards the draft. Nothing is published.

```bash
python cookbook/04_workflows/08_human_in_the_loop/dual_level_hitl/09_multi_step_mixed_hitl.py
```
