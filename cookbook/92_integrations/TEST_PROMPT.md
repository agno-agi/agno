# Checking the integrations

Read the [style guide](../STYLE_GUIDE.md) and the README for the service you
plan to exercise. From the repository root, check all scripts offline first.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive
.venv/bin/ruff check cookbook/92_integrations
.venv/bin/ruff format --check cookbook/92_integrations
```

Choose one lesson and use only the permissions and test inputs needed for it.
Record the exact command, observed result and any skipped service checks in
the corresponding folder's `TEST_LOG.md`.

- **Discord** posts messages. Use a test bot and a private channel. Verify
  a reply and a follow-up in the same thread, then stop the bot.
- **Parallel** uses paid research APIs. Start with a single search. For
  AgentOS, check `/config` before making a request. The monitor example
  creates recurring work. Run it only when intended and cancel the new
  monitor after the test.
- **SurrealDB** writes persistent memories. Use an isolated database with
  sample users. Confirm that manual updates change only the intended record.

Keep live results separate from import, construction and offline route checks.
