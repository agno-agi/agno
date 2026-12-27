# Summarize a long conversation

Compaction replaces older messages in the next request with a summary. The original runs stay in the session. The examples use an in-memory SQLite database, so each invocation starts fresh. Summaries can omit details or take more space than a short conversation. Check the reported numbers and compare the result with the original information.

Run from the repository root in an activated virtual environment. Each example makes several model requests and can incur charges. Automatic summaries depend on the length of the conversation. The small thresholds here make the behavior easy to see. Token counting through the provider can make extra requests and falls back to a local estimate on failure.

## OpenAI

Set `OPENAI_API_KEY` privately. The provider can retain responses. Agno stops using the earlier response ID when it sends a compacted conversation.

```bash
uv pip install -e libs/agno openai sqlalchemy tiktoken
```

### [Recall a travel budget](compaction.py)

Read the summary and ask for the original $4,000 budget. Change the budget and check again.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction.py
```

### [Inspect two attempts](compaction_manual.py)

The second attempt has no new messages to summarize. Add another turn between attempts and compare the two statuses.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_manual.py
```

### [Summarize asynchronously](compaction_async.py)

Ask how many pairs a class of 24 makes. The follow-up uses the summary. Change the class size to 18.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_async.py
```

### [Follow a stream](compaction_events.py)

Watch the start, completion and archive flags as batches arrive. Increase the threshold for fewer summaries.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_events.py
```

### [Find a lost detail](compaction_searchable_archive.py)

Compare the retrieved lot number with the expected value. Change the part number in the question and expected value. A model can skip a tool, so check for the search line.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_searchable_archive.py
```

### [Use another model for summaries](compaction_thresholds.py)

The answers use `gpt-6.1-terra` and the summaries use `gpt-5-mini`. Both models need access. Change which ticket details the summary should keep.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_thresholds.py
```

### [Compare two thresholds](compaction_threshold_room.py)

Both trials use the same five sets of release notes. Compare the number of summaries at 1,200 and 3,000 tokens. The shorter interval can trigger more paid calls.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_threshold_room.py
```

### [Keep recent messages by size](compaction_tail_budget.py)

Change the target of 350 tokens. It keeps whole turns, so the actual size can be larger. Choose either `uncompacted_tokens` or `uncompacted_runs`.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_tail_budget.py
```

### [Choose a token counter](compaction_token_counter.py)

Compare the local estimate with the model count. To try another counter, install `tokenizers` and append `--tokenizer /path/to/tokenizer.json` with your own local tokenizer file. The text-only estimate omits formatting overhead. This example never downloads a tokenizer.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_token_counter.py
```

### [Leave a margin](compaction_async_token_counter.py)

The async callback rounds the count up with a ten percent margin. Try a larger margin and watch the first summary.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_async_token_counter.py
```

### [Check tool requests and results](compaction_with_tools.py)

Compare the number of multiply calls with the number of results in the database. Change the pack count. The next request after compaction carries the latest tool exchange.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_with_tools.py
```

## Anthropic

Set `ANTHROPIC_API_KEY` privately. These two scripts use Claude Sonnet 4.5.

```bash
uv pip install -e libs/agno anthropic sqlalchemy tiktoken
```

### [Send history to Claude](compaction_anthropic.py)

Check which order batch triggers the first summary and compare the before and after counts. Claude receives the conversation in the request. Change the order count per month.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_anthropic.py
```

### [Keep thinking and tool results together](compaction_anthropic_thinking.py)

Compare stored calls, results and messages with thinking. Counts depend on the model. This example enables a thinking budget of 1,024 tokens.

```bash
python cookbook/02_agents/02_context_management/compaction/compaction_anthropic_thinking.py
```
