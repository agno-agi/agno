# Reasoning with an agent

Start with [native reasoning](basic_reasoning.py) to set the effort on one
request. Use [a separate model](reasoning_with_model.py) to pass a preliminary
answer to a second model.

Run from the repository root in an activated environment. Set `OPENAI_API_KEY`. Both examples can incur charges.
The second needs access to both `gpt-5.6-sol` and `gpt-6.1-terra`.

```bash
uv pip install -e libs/agno openai
python cookbook/02_agents/12_reasoning/basic_reasoning.py
python cookbook/02_agents/12_reasoning/reasoning_with_model.py
```

## Price puzzle

One model handles the whole puzzle. The ball should cost 5 cents and the bat 105 cents. Their sum is 110 cents and their difference is 100. Try changing the total to $1.20 and check both conditions again.

## Counting puzzle

The first model works through the question. The second receives that result and writes the final answer. Look for nine sheep remaining in the pen. Change “all but nine” to “nine” and check that eight remain.

To see how the answer arrives, try [streaming reasoning events](../13_advanced/reasoning_agent_events.py).
