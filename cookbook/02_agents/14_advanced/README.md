# 14_advanced

Advanced examples covering caching, compression, concurrency, events, retries, debugging, and serialization.

## Files
- `advanced_compression.py` - Advanced context compression strategies.
- `agent_run_cancel_persistence.py` - Cancel a running agent and verify partial content is persisted.
- `agent_serialization.py` - Serialize and deserialize agents.
- `background_execution.py` - Run agents in the background.
- `background_execution_structured.py` - Background execution with structured output.
- `basic_agent_events.py` - Listen to agent lifecycle events.
- `cache_model_response.py` - Cache model responses.
- `cancel_run.py` - Cancel a running agent.
- `compression_events.py` - Events during context compression.
- `concurrent_execution.py` - Run multiple agents concurrently.
- `custom_cancellation_manager.py` - Custom cancellation logic.
- `custom_logging.py` - Custom logging configuration.
- `debug.py` - Enable debug mode for verbose output.
- `metrics.py` - Access agent run metrics.
- `reasoning_agent_events.py` - Events during reasoning steps.
- `retries.py` - Retry configuration with exponential backoff.
- `tool_call_compression.py` - Compress tool call results in context.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/14_advanced/<file>.py`

### Domain-aware follow-ups

`followup_instructions.py` uses `FollowupConfig` with an agent that answers only
Python documentation questions. The same configuration works on `Team`.

`followups` takes `False`, `True` for the defaults, or a `FollowupConfig` that enables
follow-ups and carries the count, custom instructions and an optional separate model.
The top-level arguments still work on their own: `followups=True` with `num_followups`
or `followup_model`. Use one form or the other: passing a `FollowupConfig` together
with `num_followups` or `followup_model` raises `ValueError`.

| You write | You get |
|---|---|
| `followups=True` | exactly 3 suggestions |
| `followups=True, num_followups=5` | exactly 5 |
| `FollowupConfig()` | exactly 3, the same as `True` |
| `FollowupConfig(num_followups=5)` | exactly 5 |
| `FollowupConfig(max_followups=3)` | up to 3, possibly none |
| `FollowupConfig(min_followups=1, max_followups=3)` | 1 to 3 |
| `FollowupConfig(min_followups=1)` | 1 to 3 (the maximum defaults to 3) |

Inside the config, set the count with `num_followups` or with `min_followups` and
`max_followups`, not both. The maximum is enforced: extra suggestions are dropped. The
minimum is only requested from the model, so fewer can come back. With
`max_followups` alone, the model may return nothing when a declined request leaves no
useful in-scope continuation, so consumers should hide suggestion controls for an
empty list. Failed, cancelled or malformed generation produces `None`.

Every component with follow-ups enabled gets a prompt that asks the model to respect
refusals and stay within the answer's scope. This is prompt guidance, not enforcement.
Only the question, answer and follow-up instructions are sent to this call; the main
instructions, retrieved evidence and history are not copied as separate context.
Either model slot accepts a `Model` object or a `provider:model_id` string, resolved
when the component is built.

`to_dict()` and `from_dict()` on `Agent` and `Team` keep the follow-up settings in
whichever form was used. A follow-up model is stored by identity only (`id`, `name`,
`provider`), never with credentials or request headers; register the live model in a
`Registry` to keep custom endpoints or connection settings when the component is
recreated.

### Model costs

Run [model_costs.py](model_costs.py) offline to see automatic pricing and a negotiated rate.
For a normal agent, read `agent.run(...).metrics.cost`. For a stream, use the final run
output with `yield_run_output=True`. Both return the cost in USD. A provider amount,
including an explicit zero, takes precedence over any estimate.

- `cost_source` identifies `provider`, `estimated`, or `mixed` amounts.
- Run and session `cost` sum the known charges. If `unpriced_calls` is positive,
  treat the amount as a subtotal. With no known charges, `cost` is `None`.
  A provider-reported zero counts as priced. Each streamed attempt that emits a
  chunk counts separately. A successful retry can still leave an unpriced attempt.
- Evaluation totals and cost thresholds require complete coverage. An unpriced
  reader call leaves `reader_cost` and `total_cost` unknown. An unpriced judge
  leaves `judge_cost` and `total_cost` unknown.
- `metrics.details` groups usage by role, provider and model. Team totals include
  members, and workflow totals include the leaf steps. Adding them again would overcount.
  Repeated workflow step names use keys such as `read` and `read (2)`.
  AgentOS counts a tool's child run separately when it has its own stored row.
  Workflow costs include completed work while paused, failed nested attempts
  and generated answers that a reviewer skips or retries.
  With `store_executor_outputs=False`, daily totals use the saved step metrics.
  A function step can return `StepOutput(content=run.content, metrics=run.metrics)`.
  Agno uses the live agent or team run ID to count its charges once.
  For metrics restored from storage, also pass `step_run_id=run.run_id` to
  match a separately stored run.
- Gemini input includes tool-use prompt tokens. Total tokens include thoughts.
  Audio usage without provider pricing stays unknown.
- Tracing creates an `embedding.usage` span for each embedding request.
- Daily AgentOS `token_metrics` include `priced_calls` and `unpriced_calls`
  when recorded. Component totals can show both counts as zero for older records.
  In that case, pricing coverage is unknown.
- For an evaluation, `result.metrics.cost` sums known charges.
  `result.spend` shows case coverage and the subtotal for fully
  priced cases. `call_subtotal` also includes priced calls from incomplete cases.
  Reader cost includes follow-ups. Total cost adds the judge to the reader.
- An embedding batch reports its usage in the first slot. The other slots are
  `None` because the provider only reports the batch total. Embeddings created
  during a tool call or knowledge context retrieval appear under `embedding`
  in the run details.

Agno ships a [dated catalog](../../../libs/agno/agno/pricing.py) with selected
standard text and embedding rates from [OpenAI](https://developers.openai.com/api/docs/pricing),
[Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) and
[Google](https://ai.google.dev/gemini-api/docs/pricing). Estimates cover token usage.
Storage, hosted tools, taxes, regional adjustments and account credits can change the bill.
OpenAI cache writes default to 30 minutes and Anthropic writes to 5 minutes
when the provider omits the lifetime breakdown. An explicit 12-hour OpenAI
cache lifetime overrides the default. Character counts alone cannot price
token-based embeddings. Custom OpenAI, Anthropic and Gemini endpoints, Vertex AI
and unsupported service tiers need an explicit rate or a provider amount. This also
applies when the endpoint is configured on a supplied SDK client.

A local response cache hit keeps the original token metadata on the cached
response and adds no new usage to the run. A judge that returns an invalid
verdict can still incur a charge. The report keeps that cost alongside the error.

For a private deployment, call `register_pricing(provider, model_id, ModelPricing(...))`
at process startup. Use USD per million tokens for each category you expect to use.
An omitted reasoning rate uses the output rate. An omitted cache rate leaves requests
using that category unpriced. Passing `None` removes the override. Stored costs keep
their original values after a price change.

When updating the catalog, verify each rate, alias, cache lifetime and context threshold
against the provider, update `CATALOG_VERSION`, and add an offline usage fixture in
[test_pricing.py](../../../libs/agno/tests/unit/models/test_pricing.py).
