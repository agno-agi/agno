# Test Log -- 08_guardrails

### pii_detection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/02_agents/08_guardrails/pii_detection.py`. Try the default command, then add `--mask`.

**Result:** In both environments four kinds of synthetic data stopped before any model call. With masking enabled the intercepted model request contained asterisks and no raw address. The agent returned the simulated reply.

---

### prompt_injection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/02_agents/08_guardrails/prompt_injection.py`. Run the default example, then append `"Why is the sky blue?"`.

**Result:** In both environments, four matching phrases stopped before any model request. With simulated model responses, the clean question returned a science explanation.

---

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### custom_guardrail.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates custom guardrail. Ran successfully and produced expected output.
**Result:** Completed successfully in 18s.

---

### openai_moderation.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates openai moderation. Ran successfully and produced expected output.
**Result:** Completed successfully in 18s.

---

### output_guardrail.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates output guardrail. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### pii_detection.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates pii detection. Ran successfully and produced expected output.
**Result:** Completed successfully in 20s.

---

### prompt_injection.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates prompt injection. Ran successfully and produced expected output.
**Result:** Completed successfully in 4s.

---
