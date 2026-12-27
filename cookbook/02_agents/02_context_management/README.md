# Choose what the agent sees

Examples for instructions, system messages, introduction messages, and context shaping.

## Choose what changes between runs

Set `OPENAI_API_KEY` in an activated environment and use sample data. Each
script below sends requests to OpenAI and may incur charges. Run the examples
from the repository root.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/02_agents/02_context_management/instructions_via_function.py
python cookbook/02_agents/02_context_management/instructions_with_state.py
python cookbook/02_agents/02_context_management/support_context.py
```

- [Agent name](instructions_via_function.py) builds instructions from the agent itself. Rename Willow and check the introduction.
- [Workshop audience](instructions_with_state.py) asks the same question in two sessions. Compare the examples for beginners and database engineers. Remove the audience to try the fallback.
- [Support follow-up](support_context.py) uses the plan in session state and keeps up to three earlier runs in the prompt. Look for phone support followed by email. Change the plan to basic to check the policy. The temporary SQLite database disappears on exit. The provider can retain responses and continue the conversation by response ID.

For a fixed prompt, start with [the meeting notes example](../00_quickstart/agent_with_instructions.py).

## Provide a fixed policy

[Support hours](additional_context.py) adds the schedule to the system message with
`additional_context`. The customer only asks about Saturday. Look for an answer
that explains when support reopens and how to leave a message.

```bash
python cookbook/02_agents/02_context_management/additional_context.py
```

## Set the opening message

[Introduction Message](introduction_message.py) · The greeting comes before the learner’s question and the model’s answer. Change the opening line and read back the conversation. The SQLite database lives in memory.

```bash
python cookbook/02_agents/02_context_management/introduction_message.py
```

[System Message](system_message.py) · Look for three bullet points and an example about cookies. Change the audience and compare the level of detail.

```bash
python cookbook/02_agents/02_context_management/system_message.py
```

## Time and location

```bash
python cookbook/02_agents/02_context_management/instructions.py
python cookbook/02_agents/02_context_management/datetime_format.py
python cookbook/02_agents/02_context_management/location_instructions.py
```

[UTC time](instructions.py) gives the model a reference for converting
time zones. [Formatted time](datetime_format.py) uses the New York offset
for the current date. Compare the suffix with `+0000` after changing
`timezone_identifier` to `Etc/UTC`.

[Location](location_instructions.py) supplies Lisbon as a sample visitor
city. By default the server location is unknown. The optional `--lookup`
flag gets the host's public IP from ipify and sends it to ip-api.com over
unencrypted HTTP. The approximate location goes to the model. Only use the
flag if you are comfortable sharing that data. A remote server or gateway
can be far from the person using the app.

## Give an agent context for the current turn

Use `context` when the application already knows something relevant to the question. For example, it can look up the current user's preferred language before the model answers.

```python
def user_profile(run_context):
    return profiles.get(run_context.user_id)


agent = Agent(
    instructions="Answer in the user's preferred language when available.",
    context=user_profile,
)
```

Pass a string or a function that returns a string. A function can request `run_input`, `run_context`, `session`, `session_state` and `agent` by name. Any other required parameter stops the run with an error that names it. Read the question from `run_input.input_content` and resolved dependencies from `run_context.dependencies`. Use `arun()` or `aprint_response()` for an async function.

Agno resolves context once after loading the session and running pre-hooks. It sends the result inside a `<context>` block immediately before the current user message, after history. When you supply a list of messages, Agno looks for the last user message after the last assistant reply. It skips the lookup if there's no such message. Retries and tool calls reuse this turn's context. A new turn gets a fresh lookup.

If a tool pauses for confirmation, Agno leaves the context message out of the saved run. When you resume it with `continue_run()` or `acontinue_run()`, Agno runs the lookup again and sends the result before the original message. If that lookup fails, the call raises and the run stays paused. Other continuations, such as a follow-up `input` on a finished run or a retry of a failed one, send no context message. A provider that manages conversation history is not sent the new message and may still have the earlier context.

Return `None` or blank text to skip the message. A lookup error stops the run. The log names the function, the error type and the line that failed. Set `AGNO_LOG_TRACEBACKS=true` to log the full traceback. If retrieval is optional, handle the expected error in your function.

| Parameter | Use it for |
| --- | --- |
| `instructions` | How the model should behave across turns |
| `context` | Facts the model needs for this turn, such as a profile or a few retrieved documents |
| `dependencies` | Runtime values for tools and functions, such as an API client |
| `additional_context` | Text added to the system prompt |
| `additional_input` | Explicit messages such as examples before history |
| `add_knowledge_to_context` | Automatic retrieval from the configured Knowledge integration |

Use a callable when you want control over the query, filtering or formatting. Avoid enabling automatic retrieval for the same documents. Return only data the user may see. Agno labels the block as application data and leaves template variables literal. The model can still quote the content or pass it to tools.

### Prefetch an article

[Prefetch Knowledge](prefetch_knowledge.py) indexes two support articles in a fresh in-memory Chroma collection. Its async `context` function searches for one article before the model sees the question. The example sets `store=False` on OpenAI Responses.

Run `./scripts/demo_setup.sh` from the repository root and set `OPENAI_API_KEY`. OpenAI receives the articles for embedding and the matching text for the answer. These requests can incur charges.

```bash
uv pip install --python .venvs/demo/bin/python chromadb openai
.venvs/demo/bin/python cookbook/02_agents/02_context_management/prefetch_knowledge.py
```

Look for a 36-hour download window. Ask about a workspace invitation instead and look for seven days.

### History and provider storage

Agno keeps the original user input and excludes the context message from stored conversation history, memory, learning and compaction. The system prompt stays unchanged when only `context` changes. Other settings, such as `add_datetime_to_context`, can still change it.

OpenAI Chat and Responses receive separate user messages. Claude and Gemini's generateContent formatter combine adjacent user messages into ordered content blocks. Check how custom endpoints handle consecutive user messages.

Provider-managed history can retain earlier context. With OpenAI Responses, a request that uses `previous_response_id` can refer to the earlier context even though Agno didn't save the message. To replay only Agno's history, use `OpenAIResponses(store=False)` for foreground runs or set `use_previous_response_id=False` to disable automatic chaining independently of storage. Background mode requires storage.

Other providers may also carry opaque state between turns, such as Gemini thought signatures. Treat anything sent to the model as visible to that provider. Model request traces and assistant replies may also contain the data.

### Prompt caching

Agno sends the context message every turn and never stores it, so the next turn's prompt doesn't begin with the previous one. What that costs depends on how the provider caches.

| Model | Cached with `context` |
| --- | --- |
| `OpenAIResponses` (default) | Same as without. Agno sends only the new messages with `previous_response_id`, and OpenAI keeps each earlier context block. |
| `OpenAIResponses(store=False)`, `OpenAIChat` | The system prompt only. History is never read from cache on the first request of a turn. |
| `Claude` | Same as without. Agno caches the system prompt and tools, and the context message comes after both. |
| `Gemini` | Same as without from the third turn. The second turn misses the cache. |

Requests inside one turn are unaffected. Agno resolves context once per run, so every tool-loop request after the first starts with the request before it.

Measured on 2026-12-21: one session, four turns, a system prompt of about 7,000 tokens, about 900 tokens added each turn and a context that changed every turn. Cached input tokens on the fourth turn:

| Model | Without `context` | With `context` |
| --- | --- | --- |
| `OpenAIResponses(id="gpt-5.6-luna")` | 9,571 of 10,456 | 9,719 of 10,631 |
| `OpenAIResponses(id="gpt-5.6-luna", store=False)` | 9,573 of 10,448 | 6,966 of 10,527 |
| `OpenAIChat(id="gpt-5.6-luna")` | 9,568 of 10,443 | 6,967 of 10,482 |
| `Claude(id="claude-haiku-4-5", cache_system_prompt=True)` | 8,619 | 8,616 |
| `Gemini(id="gemini-3.7-flash")` | 10,334 of 12,509 | 10,352 of 12,567 |

`gpt-5.6-luna` reads from cache only when an earlier prompt is a prefix of the new one. Sending the context after the user message gave the same 6,966. `gpt-4.1-mini` matches partial prefixes and runs one turn behind instead: 9,088 cached on the fifth turn against 10,240 without `context`.

Azure OpenAI and caching on other providers were not measured.

## Shorten a long conversation

[Run the compaction examples](compaction/) to compare manual and automatic summaries, find archived details, change token limits and inspect stored tool exchanges.

## Files
- [static_context.py](static_context.py) - Describe the environment with a string.
- [user_profile.py](user_profile.py) - Look up each user's preferred language.
- [prefetch_knowledge.py](prefetch_knowledge.py) - Search Knowledge asynchronously before the first model call.
- `compaction/compaction.py` - Summarize a trip plan and check the saved budget.
- `compaction/compaction_thresholds.py` - Tune when compaction fires and how much it keeps.
- `compaction/compaction_manual.py` - Fold now with `agent.compact()`, and read the status when it declines.
- `compaction/compaction_token_counter.py` - Choose how tokens are counted: the local default, the model's own count with `use_model_token_count=True`, or any tokenizer such as Hugging Face.
- `compaction/compaction_async_token_counter.py` - Count tokens on the async path: an async `token_counter` awaited in `arun`, here the model's count plus a safety margin.
- `compaction/compaction_tail_budget.py` - Bound the kept tail by size with `uncompacted_tokens`, for agents whose turns vary in length.
- `compaction/compaction_threshold_room.py` - Size `compact_at_tokens` so a fold leaves room: too small folds every run (and warns), sized well folds every few runs.
- `compaction/compaction_searchable_archive.py` - Let the agent search history that was compacted away.
- `compaction/compaction_events.py` - Stream `CompactionStarted` / `CompactionCompleted` and show what was reclaimed.
- `compaction/compaction_async.py` - Compaction on the async path.
- `compaction/compaction_with_tools.py` - Folding a transcript that contains tool calls, without splitting a call from its result.
- `compaction/compaction_anthropic.py` - The same folding on Claude, which carries history in the request rather than by id.
- `compaction/compaction_anthropic_thinking.py` - Extended thinking plus tool calls, the hardest shape for a cut to respect.
- `few_shot_learning.py` - Demonstrates few-shot learning with example messages.
- `filter_tool_calls_from_history.py` - Filter tool calls from conversation history.
- `instructions.py` - Add the current UTC time to the agent context.
- `instructions_with_state.py` - Dynamic instructions using session state.
- `datetime_format.py` - Customize the datetime format injected into agent context.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/02_context_management/<file>.py`

## Compare history with examples

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Any session data here lasts only for the current process.

```bash
uv pip install -e libs/agno openai
```

[filter_tool_calls_from_history.py](filter_tool_calls_from_history.py) · Compare past tool calls in a weather request with the full session history. With one tool call per turn, the third request includes one prior call and the session stores three. Set the limit to zero and compare the counts.

```bash
python cookbook/02_agents/02_context_management/filter_tool_calls_from_history.py
```

[few_shot_learning.py](few_shot_learning.py) · Teach a support agent a reply pattern with two example conversations. Look for a short suggestion followed by a question. Remove the second message pair and compare the style.

```bash
python cookbook/02_agents/02_context_management/few_shot_learning.py
```

## Estimate the cost in tokens of a tool and a schema

Install `tiktoken` for local tokenization. Its first use may download a tokenizer. Compare the message count with the total after adding a tool definition and an output schema.

```bash
.venv/bin/python cookbook/02_agents/02_context_management/count_tokens.py
```

Add `--provider` with `openai` installed and `OPENAI_API_KEY` set to send the messages and tool definition to OpenAI's counting endpoint. Agno estimates the schema separately and falls back to a local estimate on failure. Use these figures for planning. Check provider usage for billing.
