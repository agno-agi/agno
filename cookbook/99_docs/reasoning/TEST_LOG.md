# Reasoning guide checks

## 25 December 2026 · Model and reasoning guides

Both environments used temporary state and simulated provider responses. Live model access and external data remain unverified.

### native_reasoning.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/native_reasoning.py`. Request a summary for an ethical dilemma.

**Result:** Both the default and `--stream` requests used medium effort and automatic summaries. Both displayed the answer without a provider summary.

---

### separate_reasoner.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/separate_reasoner.py`. Run a separate proof check, then try `--custom`.

**Result:** GPT-6.1 Terra supplied the first pass to GPT-4.1 in both modes. Only the custom request carried the additional checks.

---

### deepseek_thinking.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/deepseek_thinking.py`. Compare direct DeepSeek output and `--claude`.

**Result:** V4 Flash received the thinking option in both modes. The paired case passed the fixture reasoning content to Claude.

---

### claude_events.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/claude_events.py`. Compare formatted output with `--events`.

**Result:** Claude received a thinking budget of 1,024 tokens. The second request received the first stage's summary. The event counter measured all 12 fixture characters.

---

### azure_dilemma.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/azure_dilemma.py`. Send a non-streaming request to a named o1 deployment.

**Result:** The SDK used the configured deployment path and model ID. Missing deployment configuration stopped before any request.

---

### azure_market_data.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/azure_market_data.py`. Use the price tool with a named o3 deployment.

**Result:** The second request contained the sample price. A missing deployment stopped before any request.

---

### research_team.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/reasoning/research_team.py`. Coordinate two lookups asynchronously.

**Result:** The leader used a planning tool and delegated twice. Web and historical price results reached their respective agents and the terminal displayed the leader's calls.

---
