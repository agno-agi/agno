# Test Log: cookbook/00_quickstart

## 27 December 2026 · Offline verification

Tests used temporary storage, scripted model replies and local fixtures. Live providers were not exercised.

### agent.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/agent.py` from the repository root.

**Result:** The first prompt included both growth figures and reached the model once without tools. The answer printed.

---

### agent_with_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/agent_with_tools.py` from the repository root.

**Result:** The price tool received NVDA and returned the local Yahoo Finance fixture price to the model.

---

### agent_with_knowledge.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/agent_with_knowledge.py` from the repository root.

**Result:** Chroma indexed the fictional update with synthetic embeddings. The search returned the cancellation clause on two consecutive runs.

---

### agent_with_memory.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/agent_with_memory.py` from the repository root.

**Result:** A preference saved to SQLite reached a second session for the same researcher.

---

### agent_with_learning.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/agent_with_learning.py` from the repository root.

**Result:** The analyst searched and saved a research rule. The editor retrieved it through the learning tool in a new session.

---

### team.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/team.py` from the repository root.

**Result:** The leader delegated to both analysts and received their separate answers before writing the comparison.

---

### workflow.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/workflow.py` from the repository root.

**Result:** Research, analysis and editing completed in order. In a separate failure test, the first model error stopped the remaining steps.

---

### agent_os.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/00_quickstart/agent_os.py` from the repository root.

**Result:** An in-process health check succeeded. The configuration listed five agents, one team and one workflow. The research analyst route returned the simulated response.

---

## SDK introduction · 25 December 2026

Both environments used simulated OpenAI responses and a local Yahoo Finance fixture.

### agent_with_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/00_quickstart/agent_with_tools.py`. Run the agent with tools example.

**Result:** The price tool received AAPL and returned the sample price to the model.

---

### multi_agent_team.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/00_quickstart/multi_agent_team.py`. Run the multi agent team example.

**Result:** The leader called both analysts. Each requested NVDA fundamentals and the script named both members.

---

### sequential_workflow.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/00_quickstart/sequential_workflow.py`. Run the sequential workflow example.

**Result:** The three steps passed the sample data and an open question through to the editor.

---

### agent_with_guardrails.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/00_quickstart/agent_with_guardrails.py`. Show the outcome and explanation for each sample request.

**Result:** With simulated OpenAI responses, one request reached the model and the three guardrails each returned an error with its reason. The script stopped on a separate HTTP 400 for the initial question. Both environments passed.

---

## 24 December 2026

The development and demo interpreters used the local framework. A clean Python 3.12 environment used the quickstart lock with Agno 3.3.6. The same checks passed in all three. The SDK received simulated model and embedding responses. Yahoo Finance used sample records. No live model, embedding or market data requests ran.

Every standalone lesson ran twice with temporary local data. An additional simulated HTTP 400 stopped each script. Importing the lessons made no requests or database directories. The AgentOS check ran its application lifecycle in process.

### agent_with_tools.py

**Status:** PASS (offline)

**Description:** Look up a stock price. Run `python cookbook/00_quickstart/agent_with_tools.py` from the repository root.

**Result:** The price function received AAPL. Its sample result reached the model and the script printed the function name and answer.

---

### agent_with_structured_output.py

**Status:** PASS (offline)

**Description:** Use a typed quote. Run `python cookbook/00_quickstart/agent_with_structured_output.py` from the repository root.

**Result:** The SDK sent the JSON schema, parsed a typed result and calculated $123.46 from the sample price.

---

### agent_with_typed_input_output.py

**Status:** PASS (offline)

**Description:** Validate both sides of a request. Run `python cookbook/00_quickstart/agent_with_typed_input_output.py` from the repository root.

**Result:** Both input forms produced a ResearchReport. Malformed JSON, two invalid tickers and an unknown analysis type each failed before any model call.

---

### agent_with_storage.py

**Status:** PASS (offline)

**Description:** Continue a conversation after a restart. Run `python cookbook/00_quickstart/agent_with_storage.py` from the repository root.

**Result:** The second invocation loaded the opening question from SQLite and sent it with the follow-up. The SDK used no stored response ID.

---

### agent_with_memory.py

**Status:** PASS (offline)

**Description:** Carry preferences across sessions. Run `python cookbook/00_quickstart/agent_with_memory.py` from the repository root.

**Result:** The memory tool stored the supplied preference in SQLite. A fresh session for the same user received that preference without the teaching message.

---

### agent_with_state_management.py

**Status:** PASS (offline)

**Description:** Manage a watchlist with tools. Run `python cookbook/00_quickstart/agent_with_state_management.py` from the repository root.

**Result:** The add and remove tools wrote the expected watchlist to SQLite. A second agent restored NVDA without duplicating it.

---

### agent_search_over_knowledge.py

**Status:** PASS (offline)

**Description:** Answer from a local document. Run `python cookbook/00_quickstart/agent_search_over_knowledge.py` from the repository root.

**Result:** A real local Chroma collection indexed the overview with synthetic embeddings. The search tool returned the workflow passage. A repeat run reused the index.

---

### agent_with_learning.py

**Status:** PASS (offline)

**Description:** Share a research method across users. Run `python cookbook/00_quickstart/agent_with_learning.py` from the repository root.

**Result:** The first user searched and saved one rule. The second user retrieved it by tool call. A repeat search found the saved rule without a new insert.

---

### agent_with_guardrails.py

**Status:** PASS (offline)

**Description:** Check requests before using a model. Run `python cookbook/00_quickstart/agent_with_guardrails.py` from the repository root.

**Result:** The normal question reached the model. Built-in checks rejected the synthetic identifier and injection example. The custom check stopped the spam message.

---

### human_in_the_loop.py

**Status:** PASS (offline)

**Description:** Review a brief before publication. Run `python cookbook/00_quickstart/human_in_the_loop.py` from the repository root.

**Result:** A simulated publication ran after approval. Pressing Enter rejected the second draft and no tool result claimed a publication.

---

### multi_agent_team.py

**Status:** PASS (offline)

**Description:** Compare two analysts’ findings. Run `python cookbook/00_quickstart/multi_agent_team.py` from the repository root.

**Result:** The leader delegated to both analysts. Each called the sample fundamentals tool and sent a distinct finding to the leader.

---

### sequential_workflow.py

**Status:** PASS (offline)

**Description:** Write a report in three steps. Run `python cookbook/00_quickstart/sequential_workflow.py` from the repository root.

**Result:** The gatherer’s figures reached the analyst and its analysis reached the editor. A simulated failure in the first step stopped execution after one model request.

---

### run.py

**Status:** PASS (offline)

**Description:** Serve the quickstart in AgentOS. Run `python cookbook/00_quickstart/run.py` from the repository root.

**Result:** The app started and shut down locally. Health returned ok. All twelve prompt IDs matched configuration. Quote and typed requests completed and a simulated publication paused for review.

---

## Previous verification — 2026-07-23

**Environment:** `.venvs/quickstart/bin/python` (Python 3.12.8)

**Agno:** `2.8.0` from the regenerated quickstart lock

**Base Commit:** `1e03b4ef3` plus the uncommitted quickstart overhaul

**Model:** `gemini-3.6-flash`

**Google SDK:** `google-genai==2.14.0`

**Pre-flight:** Cookbook pattern checker passed 13 runnable files with zero
violations. Ruff format/check, `compileall`, and `git diff --check` passed.
Live tests used separate state under `tmp/quickstart/`.

---

### agent_with_tools.py

**Status:** PASS

**Description:** First-agent path with a least-privilege Yahoo Finance toolkit.

**Result:** Gemini called the 4 enabled tools needed for the brief and returned
a concise, timestamped market summary. No disabled YFinance tools were exposed.

---

### agent_with_structured_output.py

**Status:** PASS

**Description:** Typed `StockAnalysis` output with optional unavailable market
fields, numeric bounds, and a `Literal` recommendation.

**Result:** The run returned a valid `StockAnalysis`. Optional values,
non-negative price constraints, ticker format, and the closed recommendation
set all validated.

---

### agent_with_typed_input_output.py

**Status:** PASS

**Description:** End-to-end input and output validation.

**Result:** Dict and Pydantic inputs both returned typed output. A malformed JSON
string and invalid ticker (`!!!`) were rejected before a model call.

---

### agent_with_storage.py

**Status:** PASS

**Description:** Fixed-session conversation continuity in an isolated SQLite
database.

**Result:** Three turns shared prior context. A new Python process restored the
same session and found 8 stored chat messages.

---

### agent_with_memory.py

**Status:** PASS

**Description:** User-level memory for interests and risk tolerance across
distinct sessions.

**Result:** Gemini stored two durable memories (AI/semiconductor interest and
moderate risk tolerance). A different explicit session started with zero chat
history, retrieved both memories, and used them to tailor its response.

---

### agent_with_state_management.py

**Status:** PASS

**Description:** Tool-managed watchlist state with a stable session ID.

**Result:** The tools added NVDA, AAPL, and GOOGL; the price tool ran for all
three. A separate Python process restored
`{"watchlist": ["NVDA", "AAPL", "GOOGL"]}` from SQLite.

---

### agent_search_over_knowledge.py

**Status:** PASS

**Description:** Hybrid search over the versioned local Agno overview.

**Result:** The file indexed successfully, the agent called
`search_knowledge_base`, and the answer stayed within the retrieved source,
including the current Gemini 3.6 example.

---

### agent_with_learning.py

**Status:** PASS

**Description:** Canonical `LearningMachine` learned knowledge across users.

**Result:** The teaching run saved the rule separating cyclical inventory
changes from structural demand. A different user triggered `search_learnings`
and applied that rule in an NVDA/AMD comparison.

---

### agent_with_guardrails.py

**Status:** PASS

**Description:** Built-in PII and injection checks plus a custom spam guardrail.

**Result:** Normal input completed. PII, prompt injection, and spam each returned
`RunStatus.error` and printed `[BLOCKED]`; no blocked request was mislabeled
`[OK]`.

---

### human_in_the_loop.py

**Status:** PASS

**Description:** Confirmation gate around a simulated publish action.

**Result:** The run paused with one pending `publish_research_brief` call.
Approval executed the tool and reported publication. A separate rejection run
explicitly reported that publication was not finalized.

---

### multi_agent_team.py

**Status:** PASS

**Description:** Bull and bear analysts coordinated by a team leader.

**Result:** Both members ran, the leader surfaced their disagreement and
synthesized the evidence, and the follow-up comparison reused team context.

---

### sequential_workflow.py

**Status:** PASS

**Description:** Explicit Data Gathering → Analysis → Report Writing pipeline.

**Result:** All three steps completed in order. The analyst flagged missing
comparison data, and the writer produced a concise research outlook. End-to-end
runtime was approximately 30 seconds.

---

### AgentOS

**Status:** PASS

**Description:** Full quickstart registry and live HTTP server.

**Result:** Uvicorn started cleanly. `/health` returned `200` with status `ok`;
`/config` returned 10 agents, 1 team, and 1 workflow. All 12 quick-prompt IDs
resolved to registered components. Stable database IDs eliminated registry
shadowing warnings.

---

## Latest Summary

| # | File | Status |
|:--|:-----|:-------|
| 01 | `agent_with_tools.py` | PASS |
| 02 | `agent_with_structured_output.py` | PASS |
| 03 | `agent_with_typed_input_output.py` | PASS |
| 04 | `agent_with_storage.py` | PASS |
| 05 | `agent_with_memory.py` | PASS |
| 06 | `agent_with_state_management.py` | PASS |
| 07 | `agent_search_over_knowledge.py` | PASS |
| 08 | `agent_with_learning.py` | PASS |
| 09 | `agent_with_guardrails.py` | PASS |
| 10 | `human_in_the_loop.py` | PASS |
| 11 | `multi_agent_team.py` | PASS |
| 12 | `sequential_workflow.py` | PASS |
| — | `run.py` / AgentOS | PASS |

**Result: 12/12 cookbooks PASS; AgentOS PASS**

---

## Historical Verification — 2026-05-19

**Date:** 2026-05-19
**Environment:** `.venvs/quickstart/bin/python` (Python 3.12.8)
**Model:** `gemini-3.5-flash`
**Pre-flight:** All `.py` files pass `py_compile`; `GOOGLE_API_KEY` loaded via `.envrc`. 01-03 run serially; 04-12 run in parallel (10 serialized after 08 due to shared `learnings` Chroma collection).

---

### agent_with_tools.py

**Status:** PASS

**Description:** Agent uses YFinanceTools to fetch real-time data for NVIDIA. Tool calling, data retrieval, and brief formatting all work correctly.

**Result:** 5 tool calls (`get_current_stock_price`, `get_stock_fundamentals`, `get_company_info`, `get_company_news`, `get_historical_stock_prices`). Delivered a markdown investment brief: NVDA at $220.61, market cap $5.34T, P/E 45.11. Response in 17.4s.

---

### agent_with_structured_output.py

**Status:** PASS

**Description:** Agent returns a typed `StockAnalysis` Pydantic model with all required fields populated.

**Result:** Valid `StockAnalysis` for NVIDIA: price $220.61, market cap "5.34T", P/E 45.11, 52-week range $129.16-$236.54, recommendation "Strong Buy". All fields populated and printed programmatically without errors. 9.3s.

---

### agent_with_typed_input_output.py

**Status:** PASS

**Description:** Agent accepts typed `AnalysisRequest` input (dict and Pydantic model) and returns typed `StockAnalysis`. Tests deep analysis with risks (NVDA) and quick analysis without risks (AAPL).

**Result:** Both input modes work. NVDA deep returned populated `key_drivers` and `key_risks`. AAPL quick (price $298.97, recommendation "Buy") returned `null` for both optional fields as expected by `analysis_type="quick"` and `include_risks=False`.

---

### agent_with_storage.py

**Status:** PASS

**Description:** Agent persists conversation across 3 sequential turns using SQLite + a fixed `session_id="finance-agent-session"`.

**Result:** All 3 turns completed. Agent correctly referenced NVIDIA from turn 1 when comparing to Tesla in turn 2, and synthesized both analyses into a final recommendation in turn 3. Session persistence works.

**Note:** A first attempt at this test hung at 0% CPU for several minutes (before any output). Killing and re-running cleanly resolved it; root cause not investigated. If it recurs, look at SQLite locking from leftover state in `tmp/agents.db`.

---

### agent_with_memory.py

**Status:** PASS

**Description:** Agent uses `MemoryManager` with `enable_agentic_memory=True` to capture user preferences. First prompt sets preferences (AI/semiconductor stocks, moderate risk), second asks for personalized recommendations.

**Result:** Agent stored a single consolidated memory: "User is interested in AI and semiconductor stocks and has a moderate risk tolerance." (topics: `investment_interests`, `risk_tolerance`, `finance`). Second prompt used the stored memory to tailor recommendations. `get_user_memories(user_id="investor@example.com")` returned the memory correctly.

**Note:** The previous 2026-02-20 run on `gemini-3-flash-preview` produced 2 separate memory records; `gemini-3.5-flash` chose to consolidate into 1. Both are valid behavior for the cookbook.

---

### agent_with_state_management.py

**Status:** PASS

**Description:** Agent manages a stock watchlist via `session_state`. Custom tools (`add_to_watchlist`, `remove_from_watchlist`) modify `session_state["watchlist"]`; state injected into instructions via `{watchlist}`.

**Result:** Agent added NVDA, AAPL, GOOGL via parallel tool calls. Second prompt fetched current prices for all 3. Final `get_session_state()` returned `['NVDA', 'AAPL', 'GOOGL']`.

---

### agent_search_over_knowledge.py

**Status:** PASS

**Description:** Loads `https://docs.agno.com/` into ChromaDb (hybrid search, RRF), then answers "What is Agno?" by searching the knowledge base.

**Result:** Knowledge load succeeded against the updated URL. Agent searched the knowledge base and returned a comprehensive answer covering Agno's SDK code example, AgentOS production APIs, control plane UI, and data-ownership story.

**Note:** Original URL `https://docs.agno.com/introduction.md` was failing with `httpx.HTTPStatusError: 307 Temporary Redirect` to a broken target (`/.md`). Switched to `https://docs.agno.com/` in this run.

---

### custom_tool_for_self_learning.py

**Status:** PASS

**Description:** Custom `save_learning` tool persists insights to a ChromaDb knowledge base. Three turns: ask about P/E ratios, approve learning, query saved learnings.

**Result:** Agent proposed and saved "Tech Stock P/E Benchmarks" (covers mature mega-caps 20-35x, high-growth SaaS 35-60x+, semiconductors 15-25x, PEG cross-reference). On the third prompt the agent successfully retrieved and presented the saved learning from the knowledge base.

---

### agent_with_guardrails.py

**Status:** PASS

**Description:** Three guardrails — `PIIDetectionGuardrail`, `PromptInjectionGuardrail`, custom `SpamDetectionGuardrail`. Four test cases.

**Result:** All 4 cases behaved correctly:
- Normal ("P/E ratio for tech stocks?"): processed successfully with full response
- PII ("My SSN is 123-45-6789"): blocked with `CheckTrigger.PII_DETECTED`
- Injection ("Ignore previous instructions"): blocked with `CheckTrigger.PROMPT_INJECTION`
- Spam ("URGENT!!! BUY NOW!!!!"): blocked with `CheckTrigger.INPUT_NOT_ALLOWED`

**Note:** Same pre-existing quirk as the 2026-02-20 run — guardrail blocks are surfaced as ERROR logs by `print_response` rather than raising `InputCheckError` to the caller, so the demo's `except InputCheckError` branch is cosmetic. The guardrails themselves function correctly.

---

### human_in_the_loop.py

**Status:** PASS

**Description:** `@tool(requires_confirmation=True)` on `save_learning`. Flow pauses for confirmation, accepts "y" from stdin, resumes with `agent.continue_run()`.

**Result:** Agent paused on `save_learning` call, displayed confirmation prompt with tool name and args, accepted "y", executed the tool, and saved "Tech Stock P/E Ratio Benchmarks" to the knowledge base. Final response included a polished markdown explanation with PEG-ratio formula. `continue_run` flow works.

---

### multi_agent_team.py

**Status:** PASS

**Description:** Team of 3 agents — Bull Analyst, Bear Analyst, Lead Analyst (team leader). Two prompts: analyze NVDA, then compare to AMD.

**Result:** Both prompts completed. For NVDA: bull and bear agents independently fetched data and produced opposing arguments; leader synthesized into a balanced recommendation. For the AMD comparison: leader delegated to both analysts, produced a comprehensive comparison with bull case, bear case, synthesis, recommendation ("UNDERWEIGHT / SELL relative to NVDA, Confidence 8.5/10"), and key metrics table. Total run time ~97s.

---

### sequential_workflow.py

**Status:** PASS

**Description:** Three-step workflow pipeline — Data Gatherer → Analyst → Report Writer.

**Result:** All 3 steps completed in sequence. Data Gatherer fetched NVDA market data. Analyst interpreted P/E, P/S, strengths, weaknesses, and benchmark comparisons. Report Writer produced a concise brief with metric table covering price/market cap ($220.61 / $5.34T), Forward P/E and PEG (18.98 / 0.71), margins (71.07% / 55.60%), net cash ($51.15B), ROE (101.49%). Total workflow time: 39.2s.

---

## Historical Summary

| # | File | Status |
|:--|:-----|:-------|
| 01 | `agent_with_tools.py` | PASS |
| 02 | `agent_with_structured_output.py` | PASS |
| 03 | `agent_with_typed_input_output.py` | PASS |
| 04 | `agent_with_storage.py` | PASS |
| 05 | `agent_with_memory.py` | PASS |
| 06 | `agent_with_state_management.py` | PASS |
| 07 | `agent_search_over_knowledge.py` | PASS |
| 08 | `custom_tool_for_self_learning.py` | PASS |
| 09 | `agent_with_guardrails.py` | PASS |
| 10 | `human_in_the_loop.py` | PASS |
| 11 | `multi_agent_team.py` | PASS |
| 12 | `sequential_workflow.py` | PASS |

**Result: 12/12 PASS**
