# Control the whole workflow with Python

[function_workflow.py](function_workflow.py)

Pass a single function as `steps`. It receives the workflow and a `WorkflowExecutionInput`, then schedules two posts per week. Compare the default with `--async`, `--stream` or both flags. The streaming function yields one line per output.

Run from the repository root with the [demo environment](../../../../scripts/demo_setup.sh). No key or service is needed.

```bash
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/03_function_workflows/function_workflow.py
```
