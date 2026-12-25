# Test log

## 25 December 2026 · Local service checks

### dspy_agent.py and langgraph_agent.py

**Status:** PASS (local HTTP)

**Description:** Started each AgentOS app on an isolated loopback port with temporary storage under development and demo Python.

**Result:** Both servers exposed their agent list and detail routes. A non-streaming run returned the expected text and created the corresponding SQLite database. DSPy used the configured agent-scoped model and LangGraph ran its compiled node. The DSPy predictor and LangChain model response were simulated. Development Python used the demo package directory for missing dependencies.
