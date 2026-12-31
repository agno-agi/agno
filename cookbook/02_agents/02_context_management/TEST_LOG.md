# Test Log -- 02_context_management

## 28 December 2026 · Context across turns

**PASS** Both interpreters ran all 15 top-level examples with local data and scripted replies. [support_context.py](support_context.py) replayed the first question and answer without a provider response ID. [filter_tool_calls_from_history.py](filter_tool_calls_from_history.py) kept one previous call in context, stored three calls and stopped on a simulated failure. The Chroma example retrieved only the export article with fixture embeddings. The token count used the character estimate because the tokenizer was uncached. No location lookup or live provider requests.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### static_context.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/static_context.py` from the repository root.

**Result:** The fixed SQLite environment reached the model with the question.

---

### user_profile.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/user_profile.py` from the repository root.

**Result:** The first request included Spanish and the second included English without the first user's preference.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### introduction_message.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/introduction_message.py` from the repository root.

**Result:** The saved roles were assistant, user and assistant in order. The first message contained the configured greeting.

---

### system_message.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/system_message.py` from the repository root.

**Result:** The request carried the three-bullet instruction separately from the user question.

---

## 2026-12-25 · Context and dependencies

Each example ran twice in the development environment and twice in the demo
environment using the local framework. HTTP responses were simulated and
outbound connections blocked. Live model behavior remains unverified.

### instructions.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/02_context_management/instructions.py`. Supply UTC time to the model.

**Result:** The request included the current time with a zero offset and the question about New York.

---

### datetime_format.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/02_context_management/datetime_format.py`. Format New York time.

**Result:** The request used a numeric Eastern offset without a misleading UTC suffix.

---

### instructions_with_state.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/02_context_management/instructions_with_state.py`. Compare a fixed question across two audiences.

**Result:** Each request included only its own audience. The missing-state fallback selected general readers.

---

### instructions_via_function.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/02_context_management/instructions_via_function.py`. Build instructions from the agent name.

**Result:** The request included Willow and the haiku constraint. The streamed response printed.

---

### location_instructions.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/02_context_management/location_instructions.py`. Separate a visitor city from an optional host lookup.

**Result:** The default sent Lisbon without an IP request. With `--lookup` the fixture added Oxford. A simulated connection error omitted the host location. No public IP was collected.

---

### support_context.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/02_context_management/support_context.py`. Answer a follow-up in a temporary SQLite session.

**Result:** Both turns used the enterprise policy. The default second request chained to the first response ID. With chaining disabled in the probe, the second request replayed both the prior question and answer. The temporary directory was removed.

---

## 2026-12-24 · Compare history with examples

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### filter_tool_calls_from_history.py

**Status:** PASS (offline)

**Description:** Compare past tool calls in a weather request with the full session history.

`python cookbook/02_agents/02_context_management/filter_tool_calls_from_history.py`

**Result:** Three calls were stored. The third request replayed exactly one earlier tool call without provider-side chaining.

### few_shot_learning.py

**Status:** PASS (offline)

**Description:** Teach a support agent a reply pattern with two example conversations.

`python cookbook/02_agents/02_context_management/few_shot_learning.py`

**Result:** Both user and assistant message pairs reached the model before the new support question.

## 2026-12-24 · Offline prefetch checks

Both development and demo environments imported this script without credentials or creating an agent or index. Each environment ran the example twice with network access blocked, fixed embeddings and scripted model responses. Chroma used distinct in-memory collections for the two runs. Live provider behavior and model decisions remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [prefetch_knowledge.py](prefetch_knowledge.py) | PASS (offline) | Chroma searched two in-memory articles. The first model request included the 36-hour export window in a separate context message, excluded the invitation deadline and had provider storage disabled. |

Related unit tests passed.

```bash
python -m pytest -q libs/agno/tests/unit/run/test_turn_context.py
```

> Note: entries below predate the removal of `compact_at_runs` / `compact_at_messages`.
> Compaction now triggers on `compact_at_tokens` only, or on an explicit `agent.compact()`.
> The configurations quoted here no longer construct; the observations still stand.


**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### compaction/compaction_with_tools.py

**Status:** PASS
**Description:** Folding a transcript containing tool calls. Four calculator calls across five
turns, then a question that spans them.
**Result:** 12 messages folded, 1014 -> 471 tokens. All 4 assistant tool-call turns and 4 tool
results still stored (23 messages total).

---

### compaction/compaction_anthropic.py

**Status:** PASS
**Description:** The same folding on `claude-sonnet-4-5`. Anthropic carries history in the
request rather than by id, so there is no server-side chain for compaction to sever.
**Result:** 6 messages folded, 24602 -> 7732 tokens (69% smaller).

---

### compaction/compaction_anthropic_thinking.py

**Status:** PASS
**Description:** Extended thinking (`budget_tokens=1024`) plus calculator tools - an assistant
turn is then a thinking block, a tool call, and its result, all of which must stay together.
**Result:** 18 messages folded, 7858 -> 1621 tokens (79% smaller). 15 thinking blocks preserved
in storage; no signature or pairing errors.

---

### compaction.py

**Status:** PASS
**Tier:** untagged
**Description:** Compaction with `compaction=Compaction(compact_at_runs=5, uncompacted_runs=2)` over an
8-turn session. Verified the compaction fired, the summary replaced the older turns, and the agent
still answered "remind me what my budget was" correctly from a turn that had been compacted away.
**Result:** Completed successfully. 6 messages replaced by the summary, all 16 still stored in the
session, archived at `0001.md`.

---

### compaction_thresholds.py

**Status:** PASS
**Tier:** untagged
**Description:** Token-based threshold (`compact_at_tokens=100_000`) with a cheaper summarization
model. Two short runs stayed well under the threshold.
**Result:** Completed successfully. 0 compactions, as expected for a short session.

---

### compaction_searchable_archive.py

**Status:** PASS
**Tier:** untagged
**Description:** `search_compacted_messages=True` with `compacted_token_budget=150` and manual folding, on a fresh
session per run. Shares a 30-row parts list, folds it away - no 150-token summary can carry 30 rows -
then asks for the lot number of part 23 with `print_response`, so the tool call is visible.
**Result:** 6 of 6 live runs on `gpt-5.6-luna` folded, called `search_compacted_history` (e.g.
`pattern=part 23|23|lot`, shown in the Tool Calls panel) and answered with the correct lot number,
82137. The earlier version planted three short values a summary could keep, so the final question
was often answered from the summary with no search, and reused a fixed session id across runs.

---

### compaction_events.py

**Status:** PASS
**Tier:** untagged
**Description:** Streams `CompactionStarted` / `CompactionCompleted` over six long-answer turns and
prints the token reduction each compaction achieved.
**Result:** Completed successfully. 3 compactions, reducing context by 44.6%, 55.4% and 40.7%
(for example 16787 -> 9296 tokens), each archived to its own file.

---

### compaction_async.py

**Status:** PASS
**Tier:** untagged
**Description:** Compaction on the async path via `aprint_response`.
**Result:** Completed successfully. 1 compaction.

---

### compaction_local_archive.py

**Status:** PASS
**Tier:** untagged
**Description:** `fs=LocalFileSystem(root="tmp/compaction_archive")` writes the archive to disk as
markdown instead of into the database.
**Result:** Completed successfully. Wrote a readable `0001.md` under a per-session directory.

---

### few_shot_learning.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates few shot learning. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### filter_tool_calls_from_history.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates filter tool calls from history. Ran successfully and produced expected output.
**Result:** Completed successfully in 39s.

---

### instructions.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates instructions. Ran successfully and produced expected output.
**Result:** Completed successfully in 2s.

---

### instructions_with_state.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates instructions with state. Ran successfully and produced expected output.
**Result:** Completed successfully in 13s.

---

### introduction_message.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates introduction message. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### system_message.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates system message. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### compaction/compaction_token_counter.py

**Status:** PASS
**Description:** Compares three token counters on the same two messages, then runs an agent with `Compaction(compact_at_tokens=1_500, uncompacted_runs=1, use_model_token_count=True)` on `gpt-5.6-luna` over five detailed questions.
**Result:** Every threshold check counted with the model's own `count_tokens` (4995, 8768, 13104, 12119 tokens) with no fallback. The fold happened on the fourth run: `Folded 4 messages (13072 -> 5404 tokens)`. Earlier runs declined because the fold was still under 2x the one-run tail (the fold ratio guard was then on by default; it is now opt-in via `enforce_min_fold_ratio`). `compact_at_tokens=1_500` sits below the size after a fold, so compaction warns that the next run will fold again - expected for a threshold this low.

---

### compaction/compaction_async_token_counter.py

**Status:** PASS
**Description:** Runs an agent with `arun`, `num_history_runs=10` and `Compaction(compact_at_tokens=2_800, uncompacted_runs=1, token_counter=count_with_margin)`, where `count_with_margin` is an async function returning the model's `acount_tokens` plus 10%, on `gpt-5.6-luna`. Each of five turns shares a fixed ~700-token document and asks for a one-word reply, on a fresh session per run.
**Result:** Deterministic across two runs - every size check awaited the async counter with the same counts (716 -> 787, 1430 -> 1573, 2144 -> 2358, 2858 -> 3143). The fifth run crossed the threshold and folded both times: `Folded 6 messages (2816 -> 1070 tokens)` and `(2816 -> 1147 tokens)`; only the summary's length varies. Completed in 18s.

---

### compaction/compaction_threshold_room.py

**Status:** PASS
**Description:** The same six ~700-token turns twice on `gpt-5.6-luna`, with `uncompacted_runs=1` and `compacted_token_budget=300`: first at `compact_at_tokens=1_200`, then at `3_000`.
**Result:** At 1,200 every run folded from run 3 (846-1,010 tokens left after each fold) and compaction warned on each fold that the threshold leaves too little room after the system prompt, tools and summary. At 3,000 the first fold came on run 6 (979 tokens left), with no warning. Completed in 55s.

---

### static_context.py

**Status:** PASS

**Description:** Asked which database a schema change would affect with a static environment description.

**Result:** OpenAI Responses reported the local disposable SQLite database.

---

### user_profile.py

**Status:** PASS

**Description:** Used one agent for two users with different language preferences.

**Result:** OpenAI Responses greeted Ana in Spanish and Sam in English.

---

### prefetch_knowledge.py

**Status:** PASS

**Description:** Indexed two articles in Chroma and searched for export expiration before the first model call.

**Result:** OpenAI Responses returned the 36-hour export limit and did not confuse it with the seven-day invitation limit.

---

---

### Prompt caching with `context`

**Tested:** 2026-12-21

**Status:** PASS, with one cost to know about

**Description:** Not a cookbook file. One agent per model with `add_history_to_context=True`, a system prompt of about 7,000 tokens, four turns of about 900 tokens each in one session, run once without `context` and once with a context callable that returned different text every turn. Read `input_tokens` and `cache_read_tokens` from each run's metrics. A second check called the OpenAI SDK directly for five turns with the context message before the user message, after it, and kept in the replayed history.

**Result:** Cached input tokens on the fourth turn, without and with `context`:

- `OpenAIResponses(id="gpt-5.6-luna")`: 9,571 of 10,456 and 9,719 of 10,631. No loss.
- `OpenAIResponses(id="gpt-5.6-luna", store=False)`: 9,573 of 10,448 and 6,966 of 10,527. Only the system prompt is cached, on every turn.
- `OpenAIChat(id="gpt-5.6-luna")`: 9,568 of 10,443 and 6,967 of 10,482. Same.
- `Claude(id="claude-haiku-4-5", cache_system_prompt=True)`: 8,619 and 8,616 read. No loss.
- `Gemini(id="gemini-3.7-flash")`: 10,334 of 12,509 and 10,352 of 12,567. The second turn read 0 with `context` against 8,164 without, in two runs.

OpenAI SDK directly, `gpt-5.6-luna`, cached tokens on the fifth turn: 10,442 of 11,317 with no context message, 6,966 with it before the user message, 6,966 with it after, 10,522 of 11,416 when it stayed in the replayed history. `gpt-4.1-mini`: 10,240 of 11,310 with no context message and 9,088 of 11,336 with it before the user message.

Also checked without a network: Agno sends OpenAI the history, then the context message, then the current user message, and with `previous_response_id` only the last two.

Not measured: Azure OpenAI, and caching on Bedrock, Cohere, Groq, xAI, Mistral, DeepSeek, Nvidia, Together and Cerebras.

### count_tokens.py

**Status:** PASS (local, 2026-12-25)

**Description:** Count a prompt with and without the tool and schema, then opt into provider counting.

**Result:** The local estimate rose from 13 to 83 with the cached tokenizer. After passing the tool definition directly at each call, both counting paths passed the focused type check and repeated run. Only --provider sent the tool to the simulated endpoint. The final count included the schema estimate. Verified with the development and demo interpreters with external connections blocked.

---

### additional_context.py

**Status:** PASS (offline)

**Description:** Ran the support-hours example with a simulated OpenAI Responses
transport in both development and demo environments. Also checked the existing
`system_message.py` streaming example with the same transport.

**Result:** Importing either script made no request. The support request contained
the weekday policy and the Saturday question, and the script printed the supplied
answer. A synthetic HTTP 400 propagated as an error. The second script sent its
custom audience and the cookie question and printed the streamed reply. No live
model was called and answer quality was not assessed.

---
