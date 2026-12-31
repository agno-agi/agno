# Build a tool

Call a function directly, pass agent settings to it or stream progress. Run the examples from the repository root.

## Call a tool from Python

```bash
python cookbook/91_tools/building_tools/direct_invocation.py
```
Look for two forecasts of sunny weather in London, then two dictionaries reporting 18 degrees Celsius.

Run [direct_invocation.py](direct_invocation.py) without an API key. Both a decorated
function and a toolkit accept keyword arguments through `invoke()` or `await ainvoke()`.
A toolkit with more than one registered name takes the name first, for example
`await weather.ainvoke("get_temperature", city="London")`. This leaves `name`,
`tool_name` and `arguments` available as tool inputs. Sync and async implementations
under the same name count as one tool. Unknown or ambiguous names raise `ValueError`.

- The return value keeps its Python type. For `ToolResult`, check `result.is_error`
  before using `result.content` or `result.structured_content`. Media and metadata
  stay on the result. A failed execution without a result raises `agno.exceptions.AgnoError`,
  with the original exception as its `__cause__`.
- `ainvoke()` prefers async code and runs synchronous tools in a worker. Cancelling
  the await cannot stop work already running in a thread. Use `ainvoke()` for
  async tools or hooks. Generators stay lazy. Iterate the returned generator
  with `for` or `async for`. Iteration errors surface during consumption.
- Standalone calls run the tool's validation and hooks with no Agent, Team or run
  context. Passing `agent`, `team`, `run_context` or `fc` raises `AgnoError`. Tools
  that declare `images`, `videos`, `audios` or `files` receive the values you pass.
  Active caller permissions still apply. A failed pre-hook stops the call. Use an
  Agent or Team for managed connections, approvals, user input and external execution.
- Reuse the original tool for direct calls. Tools built for a specific run,
  such as knowledge search with a bound response, raise `AgnoError`.
  Standalone caches are separate from run caches. Bound methods and closures
  keep their cached results within the same tool registration.
- Existing tool registration and callable detection stay the same. Use
  `FunctionCall.execute()` or `aexecute()` when you need the full execution record.

## Try a timer

### [Sleep](sleep_tools.py)

Run locally to pause for two seconds. Use `--seconds 5` for a longer pause. Install `openai` and set `OPENAI_API_KEY` to try the paid model call. With `--agent`, the model can request the timer through an argument-free tool. You still choose the duration. A pause blocks the calling thread.

```bash
uv pip install agno
python cookbook/91_tools/building_tools/sleep_tools.py
```

## Read Hacker News

Install `agno openai httpx` and set `OPENAI_API_KEY`. Model calls can incur charges.

### [Use a Python function as a tool](python_function_as_tool.py)

Agno exposes the function signature and docstring to the model. The function limits each lookup to five stories and links to the discussions. Try asking for two.

```bash
.venvs/demo/bin/python cookbook/91_tools/building_tools/python_function_as_tool.py
```

## Try a local tool

Use an activated environment from the repository root. Install `agno openai`, set `OPENAI_API_KEY` and choose one example. The tools use sample data locally. The agent sends prompts and tool results to OpenAI and can incur charges.

```bash
python cookbook/91_tools/building_tools/calculator_tools.py
python cookbook/91_tools/building_tools/custom_tools.py
python cookbook/91_tools/building_tools/custom_tool_events.py
```

- [Calculator](calculator_tools.py) prints the operations used to square the product of 10 and 5. Try `--mode full` to allow exponentiation, or `--mode exclude` to remove three advanced operations.
- [Custom results](custom_tools.py) prints seven return types. Look for duplicate names in the list and set. Try `--async` for the async generator.
- [Custom events](custom_tool_events.py) prints a fictional customer's profile as the tool yields it, before the model finishes. Keep `stream_events=True` to receive it.

## Pass settings to a tool

Install `httpx` for the [Hacker News lookup](agent_dependencies.py). Agno supplies the calling agent. Its dependencies set the number of public stories to read. Titles and discussion links go to OpenAI. Try a count between 1 and 5. Deleted stories can reduce the result count.

```bash
python cookbook/91_tools/building_tools/agent_dependencies.py --count 2
```

See [tool hooks](../tool_hooks/README.md) to observe individual calls or [advisor tools](../advisor_tools/README.md) to ask another model for a review.

## Compare typed tools

See [decorated tools](../tool_decorator/) for more examples.

### [Stream progress from a typed search tool](async_generator_tool_with_pydantic_args.py)

Install `openai` and set `OPENAI_API_KEY`. Model calls can incur charges. Look for a progress message followed by two gardening books. Try `--tool sync_search` to use a synchronous generator or `--tool search` to skip progress. All three tools take the same typed input.

```bash
.venvs/demo/bin/python cookbook/91_tools/building_tools/async_generator_tool_with_pydantic_args.py
```

## Report progress from a tool

Set `OPENAI_API_KEY` and install `openai`. The tool simulates resizing three images. Only the model call uses an external service.

```bash
python cookbook/91_tools/building_tools/tool_progress.py
```

Run [tool_progress.py](tool_progress.py). An async tool calls `report_tool_progress` with a
status, a message and optional data while it works. A streaming run sends each report as a
`ToolCallUpdated` event, and the tool call keeps the last one in `tool.progress`, in
`ToolCallCompleted` and on the stored run. The report never reaches the result the model reads.
`tool.progress` is only the last report: a tool that last said `working` still says so once it
has finished, so go by `ToolCallCompleted` to know the call ended.

```python
from agno.tools import report_tool_progress

async def resize_images(count: int) -> str:
    for done in range(count):
        report_tool_progress(status="working", message=f"Resizing {done + 1} of {count}", data={"done": done})
        ...
```

- Async tools an agent runs, a team member's included. A sync tool, or a team's own tool, reports
  nothing yet: the call does nothing there.
- An MCP tool running as a task reports its task's status the same way, with the task's details in
  `tool.mcp_task` (see [mcp/tasks](../mcp/tasks/README.md)).
