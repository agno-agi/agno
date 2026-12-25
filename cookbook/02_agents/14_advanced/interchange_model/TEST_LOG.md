# Test Log

### openai_gemini.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_advanced/interchange_model/openai_gemini.py`. Check the model FAQ example in both environments with simulated responses.

**Result:** Seven requests across four turns preserved all three temperatures in the last Gemini request.

---

## 24 December 2026

Ran all five scripts twice in the demo environment with real tool calls and message formatting, scripted model replies and network access blocked. Verified quiet imports separately in the development environment without boto3. No live provider behavior or credentials were tested.

### openai_chat_responses.py

**Status:** PASS (offline)

**Description:** Continue a Chat Completions exchange with Responses. Run `.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/openai_chat_responses.py` from the repository root.

**Result:** The Responses formatter paired the saved tool call with its Paris result after normalizing IDs. The new London lookup ran and reached the comparison.

---

### openai_claude.py

**Status:** PASS (offline)

**Description:** Switch between OpenAI Responses and Claude. Run `.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/openai_claude.py` from the repository root.

**Result:** All three lookups ran locally. Each model’s formatter received the earlier tool results. The final request included all three temperatures.

---

### openai_gemini.py

**Status:** PASS (offline)

**Description:** Switch between OpenAI Responses and Gemini. Run `.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/openai_gemini.py` from the repository root.

**Result:** All three lookups ran locally. Each model’s formatter received the earlier tool results. The final request included all three temperatures.

---

### claude_gemini.py

**Status:** PASS (offline)

**Description:** Switch between Claude and Gemini. Run `.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/claude_gemini.py` from the repository root.

**Result:** All three lookups ran locally. Each model’s formatter received the earlier tool results. The final request included all three temperatures.

---

### all_providers.py

**Status:** PASS (offline)

**Description:** Compare forecasts across four providers. Run `.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/all_providers.py` from the repository root.

**Result:** All four local tool results reached the final Responses request. Limiting history to three runs excluded the Paris lookup, so this example explicitly keeps four.

---
