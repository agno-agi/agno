# Performance

Start with agent construction. Compare the median and peak Python allocations with the tool and team variants. Each construction example uses one warm-up, ten timing samples and ten separate allocation samples. These measure local construction without a model call.

Use the [demo environment](../README.md#try-it-offline) from the repository root.

```bash
.venvs/demo/bin/python cookbook/20_evals/performance/instantiate_agent.py
```

All response examples need `OPENAI_API_KEY` and make paid requests. They skip warm-ups and enable just one metric to avoid repeating calls for the other metric. Storage uses two turns. The team examples run one coordinator turn, two concurrent turns or two two-turn conversations with reasoning. Delegation and memory extraction can add more requests. SQLite state persists in `tmp/evals/`.

Memory tracking measures peak Python allocations with `tracemalloc`. To inspect allocation differences across the two reasoning trials, set `debug_mode=True` on the evaluation. Run the same workload before and after a change with comparable data.

See [framework comparisons](comparison/) for the optional third-party constructors and [the benchmark suite](../../../benchmarks/agno/) for full reports.

## Examples

- [async_function.py](async_function.py) · Time a single awaited model response without extra warm-up calls.
- [db_logging.py](db_logging.py) · Save a runtime measurement to SQLite and inspect the stored evaluation.
- [instantiate_agent.py](instantiate_agent.py) · Measure the time and memory required to construct an agent.
- [instantiate_agent_with_tool.py](instantiate_agent_with_tool.py) · Measure the cost of attaching a local weather tool to an agent.
- [instantiate_team.py](instantiate_team.py) · Measure team construction while reusing an existing member.
- [response_with_memory_updates.py](response_with_memory_updates.py) · Time an answer with automatic memory updates enabled.
- [response_with_storage.py](response_with_storage.py) · Time two turns in a shared SQLite session, including loading the first answer.
- [simple_response.py](simple_response.py) · Measure the time it takes an agent to answer a short question.
- [team_response_with_memory_and_reasoning.py](team_response_with_memory_and_reasoning.py) · Track memory growth while a team combines forecasts and activities across two turns.
- [team_response_with_memory_multi_user.py](team_response_with_memory_multi_user.py) · Measure allocations while two users ask a travel team for advice concurrently.
- [team_response_with_memory_simple.py](team_response_with_memory_simple.py) · Measure peak allocations for a team response with memory updates.
