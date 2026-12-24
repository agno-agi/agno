# Update an agent’s tools

Install `agno`, `openai` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges.

### [Add a tool after the first question](add_tool_after_initialization.py)

Ask about San Francisco twice. The second request has a weather tool that returns a fixed sample forecast. Change the city to see the fallback.

```bash
.venvs/demo/bin/python cookbook/91_tools/other/add_tool_after_initialization.py
```

## Control the result of a tool call

### [Stop after a reservation](stop_after_tool_call_in_toolkit.py)

Only the reservation ends the run. Check the confirmation for seven remaining seats. All changes stay in memory.

```bash
.venvs/demo/bin/python cookbook/91_tools/other/stop_after_tool_call_in_toolkit.py
```

### [Share display settings across tools](stop_after_tool_call_dual_inheritance.py)

Compare the view before and after the request. The method updates the same object that the script prints.

```bash
.venvs/demo/bin/python cookbook/91_tools/other/stop_after_tool_call_dual_inheritance.py
```

### [Return search results directly](stop_after_tool_call.py)

Install `ddgs` for web search. The query goes to an external search service. Look for result titles and links.

```bash
.venvs/demo/bin/python cookbook/91_tools/other/stop_after_tool_call.py
```

### [Cache a single toolkit](cache_tool_calls.py)

Install `yfinance` and `ddgs`. The example sends the symbol and search terms to external services. When both calls use AAPL within 60 seconds, look for one price fetch across two requests. News searches run separately. The temporary cache disappears on exit.

```bash
.venvs/demo/bin/python cookbook/91_tools/other/cache_tool_calls.py
```
