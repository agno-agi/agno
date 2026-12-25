# Run one workflow inside another

Run these examples from the repository root with the demo environment activated. The local examples need only `agno`. The specialist router also needs `openai` and `OPENAI_API_KEY`.

## Trace a checkout

Look for depth 1 when Pricing adds shipping and depth 0 when Checkout prints a $25 total. Try `--direct` to pass the inner workflow directly instead of wrapping it in a named step.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow.py
```

## Run two workflows in parallel

Two workflows compute the ticket total and peak in parallel. A summary combines both values before the outer workflow reports 23 tickets and a peak of 8.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/deeply_nested_workflow.py
```

## [Pass a workflow directly as a step](nested_workflow_pass_direct_workflow.py)

The inner workflow counts votes and the outer step formats a newsletter line. Compare the two labels with the inner workflow name and the Python function name.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_pass_direct_workflow.py
```

## [Check a number inside a nested workflow](nested_workflow_with_condition.py)

The draft says seven people signed up. The inner workflow counts the four names on the list and corrects the figure. Run again with `--no-count` to pass through a draft without a number.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_with_condition.py
```

## [Build a list across loop iterations](nested_workflow_with_loop.py)

With `forward_iteration_output=True`, each pass sees the previous list. Look for two additions and the final reading list. The third title stays out because the loop stops as soon as the list has two entries.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_with_loop.py
```

## [Trace a nested workflow](nested_workflow_events.py)

Watch the depth change from zero to one and back. The inner workflow and outer workflow have separate run IDs. Match each step’s start and completion by its step ID.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_events.py
```

## [Route a question to a specialist](nested_workflow_with_router.py)

The default question about REST APIs goes to Technology. Try `"History of maps"` or `"Why do leaves fall?"` as a single argument to select History or General. Look for the selected desk followed by the edited answer. The specialist and editor both make model calls that can incur charges.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_with_router.py
```
