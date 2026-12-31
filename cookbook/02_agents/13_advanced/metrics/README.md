# Inspect run and session metrics

Run from the repository root in an activated environment with `OPENAI_API_KEY` set. Use sample data. Model calls can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai
```

## Read individual tool timings

[tool_call_metrics.py](tool_call_metrics.py) · Compare model usage with tool timings for two local inventory lookups. Look for separate calls for notebooks and folders, the overall token count and the per-model breakdown. Request just one product to compare.

```bash
python cookbook/02_agents/13_advanced/metrics/tool_call_metrics.py
```

## Compare token usage

[session_metrics.py](session_metrics.py) · Compare the tokens for France and Germany. The second run has its own count, while the session total includes both turns.

```bash
python cookbook/02_agents/13_advanced/metrics/session_metrics.py
```

[bookstore.py](bookstore.py) · The agent can call a sample bookstore inventory tool before answering. Compare assistant message counts, run usage and the session total. Text-only calls use no audio tokens. Cache and reasoning counts can also be zero.

```bash
python cookbook/02_agents/13_advanced/metrics/bookstore.py
```

## Trace usage by model

Each process starts fresh. The first three scripts use an in-memory database.

```bash
python cookbook/02_agents/13_advanced/metrics/background_execution_metrics.py
python cookbook/02_agents/13_advanced/metrics/multi_model_metrics.py
python cookbook/02_agents/13_advanced/metrics/session_summary_metrics.py
python cookbook/02_agents/13_advanced/metrics/streaming_metrics.py
```

- [Background requests](background_execution_metrics.py) use a local sample price. Compare the run and session totals after completion. A recorded error or cancellation raises immediately on the next poll. If 60 polls pass without a terminal status, the script times out. Closing the event loop cancels unfinished tasks.
- [Memory updates](multi_model_metrics.py) compare `model` with `memory_model`. The memory manager decides whether to save the sample preference. Try a question without personal details and compare the saved count.
- [Session summaries](session_summary_metrics.py) compare `model` with `session_summary_model` on each turn. The summary feeds the next request. Watch the session total grow. Both this example and the memory example use `gpt-5.4-mini` for extra requests.
- [Streaming](streaming_metrics.py) prints the answer first. Finish reading the stream to get the final `RunOutput`. Compare the time to the first token with the total duration. In the background example the first response timing measures a complete nonstreaming response.

The run total already includes reported usage for memory or summary calls. If a model fails to report usage, its contribution can be missing.
