# Compress tool results

Try the same three release announcements with different triggers. Look for the prices, how many results were summarized and how the character counts changed.

Run from the repository root in an activated environment with `OPENAI_API_KEY` set. The feed is fictional and local. Both the agent and the compression model can incur charges. The custom manager uses `gpt-5.4-mini` for summaries.

```bash
uv pip install -e libs/agno openai
python cookbook/02_agents/13_advanced/compression/tool_call_compression.py
python cookbook/02_agents/13_advanced/compression/advanced_compression.py
python cookbook/02_agents/13_advanced/compression/advanced_compression.py --count
python cookbook/02_agents/13_advanced/compression/compression_events.py
```

- [Summarize tool results](tool_call_compression.py) after the agent requests the announcements.
- [Change the trigger](advanced_compression.py). The custom manager uses a low token threshold. Add `--count` to trigger after two results instead.
- [Watch events](compression_events.py) as the asynchronous run progresses. If the model skips a lookup, the threshold may never be reached.
