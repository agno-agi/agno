# Test Log

### agent_memory.py

**Status:** PASS

**Description:** Two-run memory flow for the Renor MCP recipe: one server process saves a decision with `remember`, a second server process over the same vault recalls it with `get_context` and the agent answers from what it stored.

**Result:** The agent loop works end to end, with one substitution noted below. On the first turn the agent called `remember(statement=We are moving enterprise customers to annual billing from Q1.)` and confirmed the save. The MCP session then closed, and a second session started a new `renor-engine` process over the same vault. On the second turn the agent called `get_context(query=What did we decide about enterprise billing and when does it start?)` and answered "we decided to move enterprise customers to annual billing. This change is set to start in Q1." — the text only exists in the vault, not in the second run's chat history.

**Environment:**

- 2026-12-16, Ubuntu 24.04.2 LTS, x86_64
- Python 3.12.3, agno 3.3.4 (editable from this checkout at `1062192`), mcp 2.3.0
- renor-engine 1.5.3, fetched by the recipe's unpinned `npx -y renor-engine mcp`
- Node.js v22.24.0 (the server requires 22.16 or later)
- Ollama with `gemma4-e4b` (7.5B, Q4_0, tool calling) for the agent loop

**Pre-flight checks:**

- `python3 cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/91_tools/renor` — 0 violations
- `ruff check cookbook/91_tools/renor` — all checks passed
- `ruff format --check cookbook/91_tools/renor` — already formatted
- `ruff check --select I cookbook/91_tools/renor` — all checks passed

**Tool-level check (no model involved):** a deterministic script opened two `MCPTools` sessions in sequence. The first called `remember` and wrote `Memory/Daily/2026-12-16.md` into the vault; the second called `get_context` and returned the decision text. This confirms persistence across server processes independently of any model.

**Agent loop:** the packaged recipe uses `OpenAIResponses(id="gpt-5.6-luna")`. This host has no `OPENAI_API_KEY`, so the recipe's model line was substituted with `Ollama(id="gemma4-e4b")` in a temporary copy; the import changed from `agno.models.openai` to `agno.models.ollama` and nothing else did. The file as committed constructs `OpenAIResponses(id="gpt-5.6-luna")` successfully; the OpenAI call path itself was not exercised. First turn 15.3 s, second turn 5.5 s.

**Commands:**

```bash
export RENOR_VAULT_PATH=/tmp/renor-verify/vault-e2e
python cookbook/91_tools/renor/agent_memory.py   # with the model substituted as described
```

The recipe sets `DO_NOT_TRACK=1` for the server, so the run does not send Renor's anonymous usage numbers.

**Notes:**

- The recipe is written for renor-engine 1.5.3, which exposes `remember`, `get_context`, `search_text` and `retrieve_memory`. Earlier versions used different tool names (`remember_fact`, `search`), so the instructions name the current tools; the agent also sees each tool's own description at runtime.
- The vault used for the run lives outside the repository; the recipe defaults to `tmp/renor-vault` inside this folder, which is gitignored.

---
