# Decorate a tool

Install `agno openai httpx` and set `OPENAI_API_KEY`. Run the examples from the repository root. Model calls can incur charges. The headline examples read public Hacker News stories.

### [Give each tool its own instructions](toolkit_per_tool_instructions.py)

The room has 48 seats. Two groups bring 41 guests. Look for seven seats left and try changing the group sizes.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/toolkit_per_tool_instructions.py
```

### [Return a gate number directly](stop_after_tool_call.py)

Look for gate B12 in the tool output. The agent can show it without asking the model to rewrite it.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/stop_after_tool_call.py
```

### [Use decorated methods on a toolkit](tool_decorator_on_class_method.py)

The first answer should give 21 seats. The second request streams one announcement for each of three tables.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/tool_decorator_on_class_method.py
```

### [Stream headlines from a tool](tool_decorator.py)

The agent supplies the two-story limit through its dependencies. Look for the two headlines followed by the model’s comparison.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/tool_decorator.py
```

### [Read headlines asynchronously](async_tool_decorator.py)

The agent supplies the story limit through its dependencies. Change it to three and compare the headlines with the final answer.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/async_tool_decorator.py
```

### [Time a tool call](tool_decorator_with_hook.py)

Look for the elapsed time printed by the hook. It measures the Hacker News lookup separately from the model’s response.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/tool_decorator_with_hook.py
```

### [Attach instructions to one tool](tool_decorator_with_instructions.py)

Look for a discussion link for each headline. The tool exposes a different name to the model and limits each request to five items.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/tool_decorator_with_instructions.py
```

### [Cache a decorated function](cache_tool_calls.py)

The agent asks for headlines twice. Look for two results and one fetch message if the second call arrives within 60 seconds. The temporary cache disappears when the script exits.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_decorator/cache_tool_calls.py
```
