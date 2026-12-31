# Verify the reasoning cookbook

Use [the style guide](../STYLE_GUIDE.md) and the [setup instructions](README.md). Start from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/16_reasoning --recursive
.venv/bin/ruff check --select I,F cookbook/16_reasoning
.venv/bin/ruff format --check cookbook/16_reasoning
```

1. Import the examples from an empty directory with credentials unset and networking disabled. Confirm that imports leave no files behind.
2. Use simulated provider responses to exercise sync and async streams. Check a completed event, an error and a missing summary. Verify both calls when a separate reasoning model is configured.
3. Repeat the memory, knowledge and workflow scripts in fresh processes. Verify that preferences follow the sample user across sessions, room searches return the inserted note and the writer receives the title with or without style metadata.
4. For a live check, review charges and external requests in the relevant README first. Use approved sample inputs and run only examples with the required access. Check tool calls and warnings as well as the final answer. Never count characters or words as billed tokens.
5. Record the date, command, scope, result and remaining gaps for each script in the local test log. Keep offline and live results separate.
