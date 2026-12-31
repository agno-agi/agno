# Build your first agent

Start with a single question, then give the agent instructions and a tool. Each example streams its answer to the terminal.

Set `OPENAI_API_KEY` in your shell. Each example makes paid model requests. The news example also sends a search query to DuckDuckGo. Use sample information.

From the repository root, use the [demo environment](../../../scripts/demo_setup.sh) or install the dependencies in an active virtual environment.

```bash
uv pip install agno openai ddgs
python cookbook/02_agents/00_quickstart/basic_agent.py
```

## Summarize a change

[The basic agent](basic_agent.py) should tell attendees that the workshop moved to Room 8 and still starts at 10 AM. Ask for a subject line instead. Compare how much information survives.

## Give the agent instructions

```bash
python cookbook/02_agents/00_quickstart/agent_with_instructions.py
```

[The instructions](agent_with_instructions.py) tell the agent how to handle missing details. Maya has a Friday deadline. Leo has no deadline, and the room booking has no owner. Try putting unassigned tasks first.

## Add a news search

```bash
python cookbook/02_agents/00_quickstart/agent_with_tools.py
```

[The news agent](agent_with_tools.py) can call `search_news`. Open the source link to check the date and summary. Results change, and some searches return no stories. Try a different topic or change the time limit from `"w"` to `"m"` and adjust the time frame in both the instructions and the question.
