# Test Log

### agent_memory.py

**Status:** PASS

**Description:** Connects an Agno agent to the self-hosted Renor MCP server over stdio
(`npx -y renor-engine mcp`), saves a decision with `remember` in one run, and recalls it
with `get_context` in a second run that opens a new MCP session against the same vault.

**Result:** Verified on Linux x86_64 with Python 3.12.3, agno 3.3.4, mcp 2.3.0,
openai 3.69.1, renor-engine 1.5.3, and Node.js v22.24.0. The host had no
`OPENAI_API_KEY`, so the OpenAI model call was not exercised; the agent loop was
exercised by injecting an offline scripted `Model` for `OpenAIResponses` and calling the
recipe's `create_agent()` and `run()`. Run 1 called
`remember(statement=..., subject=..., predicate=..., object=...)` and received
`{"ok": true, "eventId": ...}`. Run 2 opened a new MCP session, called
`get_context(query=...)`, and received the stored fact and memory text from
`System/Memory Events Ledger.md` on disk. Direct MCP calls also confirmed that
`search_text` and `retrieve_memory` return the saved fact. The recipe passes
`cookbook/scripts/check_cookbook_pattern.py` with 0 violations, Ruff formatting and lint,
and the cookbook checks in `./scripts/validate.sh`. On the same checkout,
`./scripts/validate.sh` reports 30 mypy errors in untouched `libs/agno` files
(`db/mysql`, `models/google`, `models/aws`); none are in this recipe.

---
