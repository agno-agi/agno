# Give an agent instructions

Turn meeting notes into action items. The instructions tell the agent how to handle a missing owner or deadline.

From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/02_agents/01_quickstart/agent_with_instructions.py
```

Maya has a Friday deadline. Leo has no deadline, and the room booking has no owner. Try adding an instruction to put unassigned tasks first.

## Other examples

- [Basic agent](basic_agent.py) replies to a single prompt.
- [Agent with tools](agent_with_tools.py) uses DuckDuckGo to find a recent headline.
