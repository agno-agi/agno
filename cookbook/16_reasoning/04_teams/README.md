# Reasoning with teams

Both examples make multiple paid calls. Set `OPENAI_API_KEY` and install `openai`. The booking example needs `qdrant-client` and sends the sample booking note to OpenAI for embedding. Its vector store lives in memory for one process. The finance example also needs `ANTHROPIC_API_KEY`, `anthropic`, `ddgs` and `yfinance`. It shares research with Claude and queries search providers and Yahoo Finance.

From the repository root, use the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/04_teams/knowledge_tool_team.py
```

For 24 people only Oak is large enough, but Cedar has the whiteboard. Look for a workaround from the planner and a check from the reviewer. Reduce the group to 15 and run again.

## Examples

- [knowledge_tool_team.py](knowledge_tool_team.py) — Have a team check a workshop booking against a shared note.
- [reasoning_finance_team.py](reasoning_finance_team.py) — Check a market comparison with a research team and a Claude lead.
