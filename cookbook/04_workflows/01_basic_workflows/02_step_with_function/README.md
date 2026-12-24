# Custom workflow steps

Start with `step_with_additional_data.py`. It calls OpenAI and may incur charges. The metadata is included in the planning prompt, so use fictional details.

Run from the repository root in an active environment. Install the dependencies below and set `OPENAI_API_KEY` before running a model example.

```bash
uv pip install -U agno openai
```

## Pass editorial metadata to a function step

The planner combines the initial topic, previous research and `additional_data`. Change `priority` to `normal`, or run with `--async` to stream the research and plan as separate steps.

```bash
python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_additional_data.py
python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_additional_data.py --async
```

## Compare function and class executors

```bash
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_function.py
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_class.py
```

[step_with_function.py](step_with_function.py)

The named planning step combines the original topic with the preceding notes. The agent writes one lesson plan. For streaming, choose `--mode stream` or `--mode async`. Both variants forward the agent’s events and display the answer as it arrives. This example uses OpenAI and may incur charges.

[step_with_class.py](step_with_class.py)

Configure the callable with a limit before the workflow starts. The default selects two Python articles. Compare `--limit 1` with `--async --limit 3` to see how the same formatting rule works in an asynchronous executor. The class example needs no key.

## Supply request metadata

No key is required. Run from the repository root in the demo environment.

Compare two requests. `StepInput.additional_data` supplies the customer and priority for the first. The second falls back to normal priority.

```bash
python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_metadata.py
```

## Stream through AgentOS

From the Agno repository root, activate the demo environment and set `OPENAI_API_KEY`. OpenAI requests can incur charges. Install `"agno[os]"` and `openai` first.

Run the lesson planner on `127.0.0.1:7777`. It streams the writer’s events from a custom function and ends with a `StepOutput`. Use a private local machine with `OS_SECURITY_KEY` unset for the unauthenticated request. Stop with Ctrl+C.

```bash
python cookbook/04_workflows/01_basic_workflows/02_step_with_function/streaming_agentos.py
```

In a second terminal, submit a sample topic and watch for `RunContent` followed by `WorkflowCompleted`.

```bash
curl -N http://127.0.0.1:7777/workflows/lesson-plan/runs -F 'message=Sort titles' -F stream=true -F stream_events=true
```
