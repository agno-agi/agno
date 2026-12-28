# Team fallback test log

## 28 December 2026 · Route team leader failures

**PASS** Both environments replayed the two leaders with scripted provider failures. A rate limit selected GPT-5.4 Mini, context overflow selected Sonnet and an outage selected Haiku with the error-specific configuration. A basic 503 selected Sonnet and a 401 stopped the run.

## 27 December 2026 · Offline replay

**PASS** · All 2 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Offline team checks

Both development and demo interpreters imported each script with no credentials, output or working-directory changes. Network access was blocked. Model responses came from local HTTP fixtures. Live provider behavior and usage remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [basic_fallback.py](basic_fallback.py) | PASS (offline) | The primary delegated twice. A 503 on the leader used Claude. A rejected key and a member error surfaced without switching providers. |
| [error_specific_fallbacks.py](error_specific_fallbacks.py) | PASS (offline) | Verified both rate-limit backups, context overflow, an outage, authentication rejection and member failure. Exhausting the rate-limit list did not call the general backup. |
