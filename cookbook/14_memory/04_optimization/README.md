# Preview memory optimization

Use the [demo environment](../../../scripts/demo_setup.sh) and run from the repository root. Both examples create sample records in temporary SQLite databases. They preview the result with `apply=False`, keeping the originals available for comparison. Token counting can download tokenizer data on first use. Without a tokenizer installed, Agno estimates counts from text length.

```bash
.venvs/demo/bin/python cookbook/14_memory/04_optimization/recent_facts.py
```

[The custom strategy](recent_facts.py) keeps the two most recent facts. It requires the OpenAI package to configure the manager and makes no model request. Change `keep_count` to 1 to see just the text classifier project.

[The summary strategy](summarize_preferences.py) sends the sample piano preferences to OpenAI and can incur charges. Set `OPENAI_API_KEY` first.

```bash
.venvs/demo/bin/python cookbook/14_memory/04_optimization/summarize_preferences.py
```

Compare the original and summary token counts. Check whether the summary retains the practice schedule and the goal of learning jazz. A summary may use more tokens than a short original.
