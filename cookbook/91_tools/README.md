# Tools

Examples for using and creating tools in Agno.

## Tool Types

| Type | Description |
|:-----|:------------|
| **Built-in Tools** | Pre-built toolkits (YFinance, DuckDuckGo, etc.) |
| **Custom Tools** | Your own tools with @tool decorator |
| **MCP Tools** | Model Context Protocol servers |
| **Async Tools** | Async tool execution |

## Custom Tools

```python
from agno.tools import tool

@tool
def get_weather(city: str) -> str:
    """Get weather for a city."""
    return f"Weather in {city}: Sunny, 72F"

agent = Agent(tools=[get_weather])
```

## Report progress from a tool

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
  `tool.mcp_task` (see [mcp/tasks](mcp/tasks/README.md)).

## Call a tool from Python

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

## MCP Tools

Model Context Protocol allows connecting to external tool servers:

```python
from agno.tools.mcp import MCPTools

tools = MCPTools(servers=["npx", "-y", "@anthropic/mcp-server-filesystem"])
agent = Agent(tools=[tools])
```

## Workspace speech

`sixtydb_tools.py` uses 60db workspace voices. Set `SIXTYDB_API_KEY` and the
credentials for the agent's model. `SIXTYDB_VOICE_ID` is optional: without it,
the example calls `get_voices()` and selects the first voice in the quality
catalog. Set the voice ID explicitly to use another voice, including one from
`get_voices(model="fast")`. Voice IDs are specific to your workspace.

Run `python cookbook/91_tools/sixtydb_tools.py` from the repository root. The
example writes WAV audio to `tmp/greeting.wav`, prints the output path, and
reports when no audio is returned. Discovery and synthesis failures log
diagnostics without API keys or response bodies.

The toolkit requests mono LINEAR16 at 24 kHz and reads `audio_base64` from a
JSON object, either at the top level or under `backendResponse`. It decodes
the base64 once and removes a WAV header when present before producing an
Agno WAV audio artifact. Incompatible audio formats fail explicitly.

## HydraDB

`hydradb_tools.py` records facts as subject-predicate-object relations and
recalls them by name or by a short walk. Set `HYDRADB_TOKEN`. `HYDRADB_URI`
defaults to `bolt://127.0.0.1:7687` and `HYDRADB_GRAPH_ID` defaults to
`default`. The agent's model needs its own API key.

Start HydraDB with the Docker steps in the example docstring, install the
driver with `uv pip install neo4j`, then run
`python cookbook/91_tools/hydradb_tools.py` from the repository root.
HydraDB is source-available under the Elastic License 2.0. This example only
depends on the Neo4j driver.

## Folders

- `finance/` - FinanceTools: one finance toolkit, swappable data providers (yfinance, financialdatasets.ai)
- `mcp/` - MCP server examples
- `tool_decorator/` - Custom tool patterns
- `tool_hooks/` - Pre/post processing
- `async/` - Async execution
