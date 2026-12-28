# LangGraph checks

## 28 December 2026 · langgraph_session_agentos.py

**PASS** Both interpreters registered langgraph-search-agent before a model key was present. The compiled graph reused one model for two simulated responses and called DDGS once with a three-result limit. Verified the source reached the next graph step and confirmed PostgreSQL configuration. No live search, model or database connection.

## 28 December 2026

Both development and demo Python ran the five standalone scripts with network access blocked. The station board uses no model. The other scripts ran compiled graphs with simulated LangChain model responses, real tools and temporary storage. No live model calls were made.

### langgraph_time_travel.py

**Status:** PASS offline

**Result:** Kyoto and Osaka appeared first. Replay returned Kyoto. The fork contained only the new Tokyo question and its platform 8 answer.

### langgraph_basic.py

**Status:** PASS offline

**Result:** A scripted chat model chunk reached Agno’s streaming printer.

### langgraph_session.py

**Status:** PASS offline

**Result:** The second model input contained the Kyoto question and first answer. SQLite returned two runs.

### langgraph_tools.py

**Status:** PASS offline

**Result:** The tool node returned 10:15 and 600 yen for Kyoto before the chatbot completed its reply.

### langgraph_tools_session.py

**Status:** PASS offline

**Result:** The second turn retained Osaka. The final turn included the 11:30 and 900 yen tool messages. SQLite stored the departure and fare tools on separate turns.
