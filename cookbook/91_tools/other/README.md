# Update an agent’s tools

Install `agno`, `openai` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges.

### [Add a tool after the first question](add_tool_after_initialization.py)

Ask about San Francisco twice. The second request has a weather tool that returns a fixed sample forecast. Change the city to see the fallback.

```bash
.venvs/demo/bin/python cookbook/91_tools/other/add_tool_after_initialization.py
```
