# Team tool result compression

Compare two fictional vendor quotes. The leader gets both prices and delegates the first-month calculation to an analyst. The quotes come from a local function. The leader, analyst and compression model make paid OpenAI requests.

Install `agno` and `openai`, set `OPENAI_API_KEY` and run one command from the repository root.

```bash
python cookbook/03_teams/09_context_compression/tool_call_compression.py
python cookbook/03_teams/09_context_compression/tool_call_compression.py --async
python cookbook/03_teams/09_context_compression/tool_call_compression_with_manager.py
python cookbook/03_teams/09_context_compression/tool_call_compression_with_manager.py --tokens
```

Look for Atlas at $40 including training and Beacon at $55 with training. Check the number of results summarized and compare the character counts. The result depends on which tools the leader calls.

The default threshold is three tool results. The custom manager uses a separate model to summarize after two results. Add `--tokens` to try a deliberately low token threshold instead. Raise it to see what happens when the context stays below the limit.
