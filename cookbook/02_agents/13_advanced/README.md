# Manage agent execution

## Save and reload an agent

Run from the repository root in an activated environment. Start without an API key. [Recreate a release editor](agent_serialization.py) from a dictionary and load a saved version from in-memory SQLite. Check that both copies retain the instruction to preserve dates and version numbers.

```bash
uv pip install -e 'libs/agno[sqlite]' openai
python cookbook/02_agents/13_advanced/agent_serialization.py
python cookbook/02_agents/13_advanced/custom_logging.py
```

[Configure logging](custom_logging.py) shows a warning on the console and appends both messages to `tmp/agent.log`. Run it twice and compare the file.

## Choose what to inspect

| Goal | Start here |
| --- | --- |
| Limit active runs, cancel a request or resume a stream | [Background runs](background/) |
| Summarize large tool results and adjust the trigger | [Compression](compression/) |
| Compare tool timings, token usage and model costs | [Metrics](metrics/) |
| Keep the same conversation when changing providers | [Switch models](interchange_model/) |

## Compare repeated requests

Set `OPENAI_API_KEY` for the remaining examples. Model calls can incur charges. Use sample prompts for debugging because logs can include the full conversation.

```bash
python cookbook/02_agents/13_advanced/cache_model_response.py
python cookbook/02_agents/13_advanced/retries.py
```

The cache example sends the same prompt twice. Look for one cache entry and matching answers. A temporary directory keeps each invocation independent. Try changing the second prompt and check the entry count again.

The retry example allows three retries with an increasing delay for transient errors. If the first request succeeds, it prints one reminder and exits.

## Watch requests run

```bash
python cookbook/02_agents/13_advanced/basic_agent_events.py
python cookbook/02_agents/13_advanced/reasoning_agent_events.py
python cookbook/02_agents/13_advanced/concurrent_execution.py
python cookbook/02_agents/13_advanced/debug.py
```

- [Watch a lookup](basic_agent_events.py) and the streamed response. Look for the DEMO price of $42.00.
- [Watch reasoning events](reasoning_agent_events.py) with `gpt-5.6-sol` and `gpt-6.1-terra`. The workshop should start at 2:30 pm.
- [Summarize notes concurrently](concurrent_execution.py). One editor handles three requests and displays the summaries in input order.
- [Compare debug settings](debug.py) for a whole agent and a single request.

## Keep suggestions on topic

```bash
python cookbook/02_agents/13_advanced/followup_instructions.py
```

`followup_instructions.py` uses `FollowupConfig` with an agent that answers only
Python documentation questions. Look for a short refusal of a poetry request and up to three relevant questions. The same configuration works on `Team`.

`followups` takes `False`, `True` for the defaults, or a `FollowupConfig` that enables
follow-ups and carries the count, custom instructions and an optional separate model.
You can also use `followups=True` with `num_followups` or `followup_model`.
Passing a `FollowupConfig` together
with `num_followups` or `followup_model` raises `ValueError`.

| Configuration | Requested count |
|---|---|
| `followups=True` | exactly 3 suggestions |
| `followups=True, num_followups=5` | exactly 5 |
| `FollowupConfig()` | exactly 3, the same as `True` |
| `FollowupConfig(num_followups=5)` | exactly 5 |
| `FollowupConfig(max_followups=3)` | up to 3, possibly none |
| `FollowupConfig(min_followups=1, max_followups=3)` | 1 to 3 |
| `FollowupConfig(min_followups=1)` | 1 to 3 (the maximum defaults to 3) |

Inside the config, choose either a fixed count with `num_followups` or a range with
`min_followups` and `max_followups`. Agno drops extra suggestions above the maximum. The
minimum is only requested from the model, so fewer can come back. With
`max_followups` alone, the model may return nothing when a declined request leaves no
useful in-scope continuation, so consumers should hide suggestion controls for an
empty list. Failed, cancelled or malformed generation produces `None`.

Every component with follow-ups enabled gets a prompt that asks the model to respect
refusals and stay within the answer's scope. Check the suggestions before displaying them.
The follow-up call receives only the question, answer and follow-up instructions. It
omits the main instructions, retrieved evidence and conversation history as separate context.
Either model slot accepts a `Model` object or a `provider:model_id` string, resolved
when the component is built.

`to_dict()` and `from_dict()` on `Agent` and `Team` keep the follow-up settings in
whichever form was used. A follow-up model is stored by identity only (`id`, `name`,
`provider`), without credentials or request headers. Register the live model in a
`Registry` to keep custom endpoints or connection settings when the component is
recreated.
