# Update an agent’s tools

Install `agno`, `openai` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges.

### [Add a tool after the first question](add_tool_after_initialization.py)

Ask about San Francisco twice. The second request has a weather tool that returns a fixed sample forecast. Change the city to see the fallback.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/add_tool_after_initialization.py
```

## Control the result of a tool call

### [Stop after a reservation](stop_after_tool_call_in_toolkit.py)

Only the reservation ends the run. Check the confirmation for seven remaining seats. All changes stay in memory.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/stop_after_tool_call_in_toolkit.py
```

### [Share display settings across tools](stop_after_tool_call_dual_inheritance.py)

Compare the view before and after the request. The method updates the same object that the script prints.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/stop_after_tool_call_dual_inheritance.py
```

### [Return search results directly](stop_after_tool_call.py)

Install `ddgs` for web search. The query goes to an external search service. Look for result titles and links.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/stop_after_tool_call.py
```

### [Cache a single toolkit](cache_tool_calls.py)

Install `yfinance` and `ddgs`. The example sends the symbol and search terms to external services. When both calls use AAPL within 60 seconds, look for one price fetch across two requests. News searches run separately. The temporary cache disappears on exit.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/cache_tool_calls.py
```

## Choose what a tool can do

### [Preview a typed assignment](complex_input_types.py)

Look for Maya, her two skills, a high priority and the January 15 deadline. The tool displays a preview and keeps no records.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/complex_input_types.py
```

### [Confirm a lookup before it runs](human_in_the_loop.py)

The model request comes first. Press Enter to skip the lookup, or type `y` to fetch two public headlines. Install `httpx` for the lookup.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/human_in_the_loop.py
```

### [Filter built-in tools](include_exclude_tools.py)

Install `ddgs` for external web search. Check the list of available tools, then look for the half-marathon distance of 21.0975 km and a source.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/include_exclude_tools.py
```

### [Expose one custom tool](include_exclude_tools_custom_toolkit.py)

The toolkit includes a method to remove a sample profile. Only the lookup is available to the model. Check the printed profiles after the request.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/include_exclude_tools_custom_toolkit.py
```

### [Remember the last answer](session_state_tool.py)

Watch the saved answer change from Paris to Berlin. Japan is missing from the local directory so the last lookup clears the previous answer. The session stays in memory.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_configuration/session_state_tool.py
```
