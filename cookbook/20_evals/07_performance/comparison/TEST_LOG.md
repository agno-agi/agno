# comparison test log

## 28 December 2026

### Six framework constructors

**Status:** PASS (offline)

**Description:** Ran all six comparison scripts in the dedicated performance environment with keys cleared and network access blocked.

**Result:** All six completed the construction and allocation measurements. Five optional frameworks were unavailable in the demo environment. No models were called.

---

## 2026-12-24 · Offline checks

Ran each file with the separate performance environment. Used temporary home and working directories with keys unset, network access blocked and optional provider telemetry disabled.

### [autogen_instantiation.py](autogen_instantiation.py)

**PASS** The optional framework imported without a key. Ten runtime samples and ten memory samples completed after one warm-up. No inference.

### [crewai_instantiation.py](crewai_instantiation.py)

**PASS** The optional framework imported without a key. Ten runtime samples and ten memory samples completed after one warm-up. No inference.

### [langgraph_instantiation.py](langgraph_instantiation.py)

**PASS** The optional framework imported without a key. Ten runtime samples and ten memory samples completed after one warm-up. No inference.

### [openai_agents_instantiation.py](openai_agents_instantiation.py)

**PASS** The optional framework imported without a key. Ten runtime samples and ten memory samples completed after one warm-up. No inference.

### [pydantic_ai_instantiation.py](pydantic_ai_instantiation.py)

**PASS** The optional framework imported without a key. Ten runtime samples and ten memory samples completed after one warm-up. No inference.

### [smolagents_instantiation.py](smolagents_instantiation.py)

**PASS** The optional framework imported without a key. Ten runtime samples and ten memory samples completed after one warm-up. No inference.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

> Tests not yet run. Run each file and update this log.

### autogen_instantiation.py

**Status:** PENDING

**Description:** Measures AutoGen agent instantiation performance.

---

### crewai_instantiation.py

**Status:** PENDING

**Description:** Measures CrewAI agent instantiation performance.

---

### langgraph_instantiation.py

**Status:** PENDING

**Description:** Measures LangGraph react-agent instantiation performance.

---

### openai_agents_instantiation.py

**Status:** PENDING

**Description:** Measures OpenAI Agents SDK instantiation performance.

---

### pydantic_ai_instantiation.py

**Status:** PENDING

**Description:** Measures PydanticAI agent instantiation performance.

---

### smolagents_instantiation.py

**Status:** PENDING

**Description:** Measures Smolagents tool-calling agent instantiation performance.

---
