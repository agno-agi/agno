# Test Log -- 07_guardrails

## 28 December 2026 · Guardrails before and after generation

**PASS** Both Python environments blocked all four default local requests with no key and no outbound calls. Scripted responses exercised the hint, masked email, clean receipt, science question, combined research checks and minimum answer length. Simulated moderation accepted a clean request and rejected a flagged request or service failure. Checked focused categories, a missing image and missing DeepKeep settings.

A short rejected reply previously appeared in the exception message. Regression tests now check that [output_guardrail.py](output_guardrail.py) and [deepkeep_ai_firewall.py](deepkeep_ai_firewall.py) omit the rejected text from standard output, standard error and the exit message. The firewall was simulated. Live moderation and firewall services remain unverified.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### output_guardrail.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/07_guardrails/output_guardrail.py` from the repository root.

**Result:** The post-hook accepted a longer answer and returned an error status for a five-character response.

---

## 27 December 2026 · Offline verification

Tests used temporary storage, scripted model replies and local fixtures. Live providers were not exercised.

### research_guardrails.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/07_guardrails/research_guardrails.py` from the repository root.

**Result:** The normal question reached the model once. All three invalid requests returned error statuses without a model call.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### deepkeep_ai_firewall.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/07_guardrails/deepkeep_ai_firewall.py` from the repository root.

**Result:** Four missing settings stopped startup. With a substitute DeepKeep adapter, Agno ran both hooks for an accepted answer, skipped generation after an input rejection and rejected a blocked draft. The SDK was unavailable. Live enforcement remains unverified.

---

## Offline checks on 24 December 2026

The development and demo interpreters ran each example with simulated OpenAI responses in a temporary directory. Imports made no requests. Ruff, mypy and the cookbook pattern check passed. No live API calls were made.

### openai_moderation.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Moderate a question before asking the agent. Entry point `python cookbook/02_agents/07_guardrails/openai_moderation.py`.

**Result:** Both interpreters passed 15 simulated runs and two argument checks. Rejections, service errors and empty moderation results stopped before generation. A flag outside the selected pair passed only in focused mode. Inert JPEG marker bytes reached both intercepted requests. A non-JPEG and conflicting options stopped before any request. Six additional checks used separate synchronous and asynchronous instances with background hooks enabled. The guardrail ran inline in both modes.

---

### mixed_hooks.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Log only request length before checking for personal details. Entry point `python cookbook/02_agents/07_guardrails/mixed_hooks.py`.

**Result:** The email stopped the run without a model request. The clean question reached the model. A simulated generation failure returned ERROR without a reply. The synthetic address stayed out of captured output and requests.

---

### pii_detection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/02_agents/07_guardrails/pii_detection.py`. Try the default command, then add `--mask`.

**Result:** In both environments four kinds of synthetic data stopped before any model call. With masking enabled the intercepted model request contained asterisks and no raw address. The agent returned the simulated reply.

---

### prompt_injection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/02_agents/07_guardrails/prompt_injection.py`. Run the default example, then append `"Why is the sky blue?"`.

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

### custom_guardrail.py

**Status:** PASS (local, 2026-12-25)

**Description:** Check the default request, the optional hint and both async input types.

**Result:** With no key, the default run returned ERROR with the guardrail message before any provider request. The hint made one simulated request. Async agent and team inputs passed the same case-insensitive check. Verified with the development and demo interpreters with external connections blocked.

---
