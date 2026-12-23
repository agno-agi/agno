# Scorer cookbook test log

### cookbook/09_evals/scorers/01_tool_results.py

**Status:** PASS

**Description:** Ran five scenarios in both sync and async mode with scripted provider responses and real tool execution. Checked JSON replay, edited result text, output, citations and custom scoring.

**Result:** All ten runs matched expectations. Each invalid payload emitted the expected schema warning. Only JSON text passed replay with the explicit schema.

---

### cookbook/09_evals/scorers/02_live_scorers.py

**Status:** PASS

**Description:** Ran an OpenAIResponses agent with a typed refund tool and scored the response against a fixed reference.

**Result:** All five checks passed for 30 days. The numeric judge gave 9/10. The altered 60-day claim retained valid citation formatting and failed grounding as expected.

---

### cookbook/09_evals/scorers/01_tool_results.py

**Status:** PASS

**Description:** Repeated the offline checks after moving the validation verdict into function execution.

**Result:** Both execution paths preserved live scoring, edited-result rejection and JSON replay behavior. Plain tools still returned their original text.

---
