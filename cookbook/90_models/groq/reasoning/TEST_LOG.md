# TEST_LOG

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Development used the cached Groq SDK. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | Sent low, medium and high effort to GPT-OSS. Both display modes succeeded. Invalid effort was rejected before sending. |

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `demo_deepseek_qwen.py` | PASS | Captured one prompt with the configured model. |
| `finance_agent.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `demo_qwen_2_5_32B.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |

## 2026-12-24 · Provider requests and tools

**Status:** PASS offline. Imported without credentials and ran each example twice in development and demo where dependencies were available. Provider SDK requests used a local test transport with simulated responses. Network access was blocked. Live provider access, tool availability and answer quality remain unverified. Development used the Groq SDK installed in the demo environment. External data used fixtures.

- `python cookbook/90_models/groq/reasoning/demo_deepseek_qwen.py` — Both Qwen stages ran and the second received the first stage’s text.
- `python cookbook/90_models/groq/reasoning/demo_qwen_2_5_32B.py` — Fixed vectors with real LanceDB brought the recipe and the 18:40 start time into the prompt. The index was removed on exit. Empty insertion stopped before chat. Development only, demo lacks LanceDB.
- `python cookbook/90_models/groq/reasoning/finance_agent.py` — Price, fundamentals and analyst recommendations from a simulated ticker all reached the final request.
