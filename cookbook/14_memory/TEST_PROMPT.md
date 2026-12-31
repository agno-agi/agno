# Verify memory examples

Follow the [cookbook guide](../STYLE_GUIDE.md). Use a clean working directory, synthetic data and the demo interpreter.

1. Check imports without provider credentials. They should not write records, launch a model or start a service.
2. Run the standalone manager, chronological search and custom optimization examples twice. Compare the changed name, order of facts and retained memories. Token counting may need a cached tokenizer.
3. For model-dependent checks, distinguish local fixtures from live answers. Check that user IDs stay separate and that new sessions receive the intended memories.
4. Follow the [provider guide](05_integrations/README.md) before any external run. Keep persistent writes and feedback explicit. Never point a test at an existing user's profile.
5. Record the result and any untested behavior for each file in its nearest test log.

From the repository root, run the recursive check.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/14_memory --recursive
```
