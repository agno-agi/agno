# Plan a river crossing

Give an agent two tools. It can use `think` to plan a trip and `analyze` to
check whether either bank is unsafe. The model chooses which tools to call.

Install `agno` and `openai`, set `OPENAI_API_KEY` and run [river_crossing.py](river_crossing.py)
from the repository root. The puzzle goes to OpenAI. Each tool call can lead
to another paid request.

```bash
python cookbook/16_reasoning/00_quickstart/river_crossing.py
```

## Check the answer

The chicken must cross first. If the farmer takes the fox, the chicken eats
the grain. If the grain goes first, the fox eats the chicken.

Look for seven trips, counting returns. When the farmer takes the second
item across, the chicken must come back. Try asking the agent to start
with the grain and explain where that plan fails.

Next, [check a workshop booking](../01_tools/knowledge_tools.py) against a
source or [compare two models](../03_agents/) on the same question.
